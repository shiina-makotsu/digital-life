"""在明确启用和预算许可后，按角色的主模型为已领取对话草稿生产一次正文。"""

import hashlib
import json
from datetime import datetime
from time import perf_counter_ns

from cryptography.fernet import InvalidToken
from sqlalchemy import text

from digital_life.adapters.models.activity_evidence import attach_room_evidence
from digital_life.adapters.models.binding import resolve_model_binding
from digital_life.adapters.models.budget import (
    BudgetLedger,
    BudgetLimits,
    BudgetRequest,
    Estimate,
    RateCard,
    TokenUsage,
    WindowLimit,
)
from digital_life.adapters.models.policy import LOCAL_ACK, POLICIES
from digital_life.adapters.models.providers import generate_reply, provider_cipher
from digital_life.adapters.storage.outbox import Outbox, bound_sources_are_current, ready
from digital_life.adapters.storage.personas import effective_persona, persona_revision
from digital_life.cognition.persona import Persona, utf8_prefix
from digital_life.cognition.persona_fields import DEFAULT_FIELDS
from digital_life.errors import ApplicationError
from digital_life.plugins.skills import matching_instructions
from digital_life.runtime.store import RuntimeTransaction

OUTPUT_TOKENS = 384


class ConfiguredChat:
    def __init__(self, engine, key: bytes, day_cost: int, rate_ceiling: int, persona_path=None):
        self.engine = engine
        self.cipher = provider_cipher(key)
        self.rates = RateCard(rate_ceiling, rate_ceiling, rate_ceiling, rate_ceiling)
        self.fallback_persona = (
            Persona.load(persona_path) if persona_path else Persona.from_fields(DEFAULT_FIELDS)
        )
        self.ledger = BudgetLedger(
            engine,
            BudgetLimits(
                round=WindowLimit(Estimate(6500, day_cost)),
                hour=WindowLimit(Estimate(16000, day_cost)),
                day=WindowLimit(Estimate(50000, day_cost)),
            ),
        )

    def _reserve(self, character: str, subject: str, item: dict, now: datetime):
        if item["content"].get("text") != LOCAL_ACK or not item.get("reply_to_platform_message_id"):
            return None
        with self.engine.begin() as connection:
            tx = RuntimeTransaction(connection, character, now)
            row = Outbox.get(tx, item["delivery_id"])
            grant = Outbox(tx.connection.engine).sender_grant(tx, subject, row)
            attempt = Outbox.attempt(tx, row, item["lease_id"])
            if (
                row["status"] != "leased"
                or row["active_lease_id"] != item["lease_id"]
                or not attempt
                or attempt["scope_revision"] != grant["scope_revision"]
                or not ready(tx, tx.now)
                or not bound_sources_are_current(tx, row, tx.now)
            ):
                return None
            managed = connection.execute(
                text("""
                SELECT c.kind FROM channel_accounts a JOIN channel_conversations c USING (character_id,channel_id)
                WHERE a.character_id=:character AND a.channel_id=:channel AND c.conversation_id=:conversation
            """),
                {
                    "character": character,
                    "channel": row["channel_id"],
                    "conversation": row["conversation_id"],
                },
            ).scalar_one_or_none()
            profile = resolve_model_binding(connection, character, "main") if managed else None
            cue = (row["memory_binding"] or {}).get("cue")
            if not profile or not cue:
                return None
            raw = connection.execute(
                text("""
                SELECT LEFT(payload #>> '{content,text}', :limit) FROM inbox
                WHERE character_id=:character AND channel_id=:channel AND event_id=:event
            """),
                {
                    "character": character,
                    "channel": row["channel_id"],
                    "event": cue["event_id"],
                    "limit": min(1200, POLICIES[tx.state["mode"]].context_limit),
                },
            ).scalar_one_or_none()
            if not raw or not raw.strip():
                return None
            mode = tx.state["mode"]
            input_budget = min(4200, POLICIES[mode].context_limit * 2)
            persona_limit = input_budget // 3
            skill = matching_instructions(connection, character, raw, persona_limit // 2)
            revision, current_persona = effective_persona(
                connection, character, self.fallback_persona
            )
            persona = current_persona.chat_context(
                "private" if managed == "private" else "group",
                persona_limit - (len(skill.encode()) + 2 if skill else 0),
            )
            if skill:
                persona = "\n\n".join(part for part in (persona, skill) if part)
            message = utf8_prefix(
                attach_room_evidence(tx, utf8_prefix(raw, input_budget // 2)),
                input_budget - len(persona.encode()),
            )
            try:
                secret = self.cipher.decrypt(profile["key_ciphertext"]).decode()
            except InvalidToken:
                return None
            request_id = "configured-reply:" + item["delivery_id"]
            # 同一条来信只保留一个预算请求。握手结果丢失时，租约重领也不再次发起付费推理。
            if connection.execute(
                text("""
                SELECT 1 FROM model_budget_requests WHERE character_id=:character AND request_id=:request
            """),
                {"character": character, "request": request_id},
            ).scalar_one_or_none():
                return None
            estimate = TokenUsage(
                len(message.encode())
                + len(persona.encode())
                + len(current_persona.name.encode())
                + 480,
                OUTPUT_TOKENS,
            )
            reservation = self.ledger.reserve(
                character,
                BudgetRequest(
                    request_id=request_id,
                    round_id=request_id,
                    lane="human",
                    mode=tx.state["mode"],
                    capability="brain.reply",
                    scene="incoming_chat",
                    model_id="provider:"
                    + profile["provider_id"]
                    + "/"
                    + hashlib.sha256(profile["model_id"].encode()).hexdigest(),
                    rate_version="configured-ceiling-v1",
                    rates=self.rates,
                    estimate=Estimate(estimate.total_tokens, self.rates.charge(estimate)),
                ),
                tx.now,
                connection=connection,
            )
            if reservation.status != "reserved" or not self.ledger.start_request(
                character, request_id, tx.now, connection=connection
            ):
                return None
            return profile, secret, message, persona, current_persona.name, revision, request_id

    def render(self, character: str, subject: str, item: dict, clock) -> None:
        try:
            context = self._reserve(character, subject, item, clock())
        except ApplicationError:
            return
        if context is None:
            return
        profile, secret, message, persona, name, revision, request_id = context
        start = perf_counter_ns()
        try:
            reply, usage = generate_reply(
                profile["preset"],
                profile["base_url"],
                secret,
                profile["model_id"],
                message,
                OUTPUT_TOKENS,
                persona=persona,
                character_name=name,
            )
        except (ApplicationError, AttributeError, TypeError, ValueError):
            self.ledger.mark_usage_unknown(character, request_id)
            return
        if usage is None:
            self.ledger.mark_usage_unknown(character, request_id)
        else:
            self.ledger.settle(
                character,
                request_id,
                request_id,
                TokenUsage(*usage, latency_ms=(perf_counter_ns() - start) // 1_000_000),
            )
        if not reply.text:
            return
        with self.engine.begin() as connection:
            tx = RuntimeTransaction(connection, character, clock())
            row = Outbox.get(tx, item["delivery_id"])
            outbox = Outbox(connection.engine)
            try:
                grant = outbox.sender_grant(tx, subject, row)
            except ApplicationError:
                return
            attempt = outbox.attempt(tx, row, item["lease_id"])
            current = resolve_model_binding(connection, character, "main")
            if (
                row["status"] != "leased"
                or row["active_lease_id"] != item["lease_id"]
                or not attempt
                or attempt["lease_until"] <= tx.now
                or attempt["scope_revision"] != grant["scope_revision"]
                or attempt["dispatch_generation"] != tx.state["dispatch_generation"]
                or not ready(tx, tx.now)
                or not bound_sources_are_current(tx, row, tx.now)
                or current is None
                or persona_revision(connection, character) != revision
                or any(
                    current[key] != profile[key] for key in ("provider_id", "revision", "model_id")
                )
            ):
                return
            content = {"text": reply.text[:1500], "media_refs": []}
            params = {
                "character": character,
                "delivery": item["delivery_id"],
                "content": json.dumps(content),
            }
            connection.execute(
                text("""
                UPDATE deliveries SET content=CAST(:content AS jsonb)
                WHERE character_id=:character AND delivery_id=:delivery
            """),
                params,
            )
            if reply.reasoning:
                connection.execute(
                    text("""
                    INSERT INTO delivery_reasoning (character_id, delivery_id, kind, content)
                    VALUES (:character,:delivery,:kind,:reasoning)
                """),
                    {**params, "kind": reply.reasoning_kind, "reasoning": reply.reasoning},
                )
            # 递送适配器只收到正文。思考内容需用所有者凭证通过独立的存档接口读取。
            item["content"] = content
