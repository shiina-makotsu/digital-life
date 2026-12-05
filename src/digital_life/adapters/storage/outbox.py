"""The character stream lock serializes each role's delivery transitions."""

import json
from dataclasses import asdict
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Engine, RowMapping

from digital_life.adapters.storage.channel_evidence import (
    CHANNEL_EVIDENCE_PREFIX,
    channel_evidence_is_current,
    mark_reported,
)
from digital_life.adapters.storage.repository import Repository, utc_text
from digital_life.contracts import accepts_schema
from digital_life.cursors import CursorCodec, CursorScope
from digital_life.errors import ApplicationError
from digital_life.memory.types import BoundMemory, CueReference, MemoryReference, MemoryScope
from digital_life.runtime.store import RuntimeTransaction, json_value

LEASE_DURATION = timedelta(seconds=30)
DISPATCH_DURATION = timedelta(seconds=5)
REVIEW_DELAY = timedelta(minutes=10)
DRAFT_PURPOSE = "outbound_draft"
SOCIAL_AGENDA_PREFIX = "social-agenda:"
VERIFIED_PROOF_KINDS = frozenset({"local_preflight_rejection", "platform_rejection"})


def delivery_view(row) -> dict:
    return {
        "delivery_id": row["delivery_id"],
        "channel_id": row["channel_id"],
        "conversation_id": row["conversation_id"],
        "status": row["status"],
        "reconciliation_status": row["reconciliation_status"],
        "delivery_revision": row["delivery_revision"],
        "created_at": utc_text(row["created_at"]),
        "updated_at": utc_text(row["updated_at"]),
    }


def emit_delivery(tx: RuntimeTransaction, row) -> None:
    tx.emit(
        "message.delivery_changed",
        {
            key: row[key]
            for key in (
                "delivery_id",
                "conversation_id",
                "status",
                "reconciliation_status",
                "delivery_revision",
            )
        },
        source="outbox",
        channel_id=row["channel_id"],
        conversation_id=row["conversation_id"],
    )


def can_access(grant: RowMapping, channel: str, conversation: str, *, sender=False) -> bool:
    return (not sender and grant["read_all"]) or (
        channel == grant["channel_id"] and conversation in grant["conversation_ids"]
    )


def ready(tx: RuntimeTransaction, now: datetime) -> bool:
    state = tx.state
    return (
        state["runtime_status"] == "running"
        and state["sleep_phase"] == "awake"
        and state["runtime_lease_until"] is not None
        and state["runtime_lease_until"] > now
    )


def bound_sources_are_current(tx: RuntimeTransaction, row, now: datetime) -> bool:
    if row["idempotency_key"].startswith(CHANNEL_EVIDENCE_PREFIX):
        if not channel_evidence_is_current(tx, row):
            return False
    if row["idempotency_key"].startswith(SOCIAL_AGENDA_PREFIX):
        from digital_life.cognition.social import delivery_agenda_valid

        if not delivery_agenda_valid(tx, row):
            return False
    value = row["memory_binding"]
    if value is None:
        return True
    from digital_life.memory.store import MemoryStore

    binding = BoundMemory(
        scope=MemoryScope(**value["scope"]),
        scope_revision=value["scope_revision"],
        purpose=value["purpose"],
        records=tuple(MemoryReference(**ref) for ref in value["records"]),
        cue=CueReference(**value["cue"]) if value.get("cue") else None,
    )
    scope = binding.scope
    if (scope.character_id, scope.channel_id, scope.conversation_id) != (
        tx.character,
        row["channel_id"],
        row["conversation_id"],
    ):
        return False
    return MemoryStore.validate_refs(tx.connection, binding, now, purpose=DRAFT_PURPOSE)


class Outbox:
    def __init__(self, engine: Engine, cursor_codec: CursorCodec | None = None):
        self.engine = engine
        self.repository = Repository(engine)
        self.cursor_codec = cursor_codec

    @staticmethod
    def get(tx: RuntimeTransaction, delivery_id: str):
        row = (
            tx.connection.execute(
                text("""
            SELECT * FROM deliveries
            WHERE character_id = :character AND delivery_id = :delivery
        """),
                {"character": tx.character, "delivery": delivery_id},
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ApplicationError(404, "not_found")
        return row

    @staticmethod
    def channel_state(tx: RuntimeTransaction, channel: str) -> tuple[bool, int]:
        row = tx.connection.execute(
            text("""
            SELECT enabled, generation FROM delivery_channels
            WHERE character_id = :character AND channel_id = :channel
        """),
            {"character": tx.character, "channel": channel},
        ).one_or_none()
        return (True, 0) if row is None else (row.enabled, row.generation)

    @staticmethod
    def set_channel_enabled(tx: RuntimeTransaction, channel: str, enabled: bool) -> None:
        tx.connection.execute(
            text("""
            INSERT INTO delivery_channels (character_id, channel_id, enabled, generation)
            VALUES (:character, :channel, :enabled, 1)
            ON CONFLICT (character_id, channel_id) DO UPDATE SET
                enabled = EXCLUDED.enabled, generation = delivery_channels.generation + 1
            WHERE delivery_channels.enabled <> EXCLUDED.enabled
        """),
            {"character": tx.character, "channel": channel, "enabled": enabled},
        )

    @staticmethod
    def has_target_sender(tx: RuntimeTransaction, channel: str, conversation: str) -> bool:
        return tx.connection.execute(
            text("""
            SELECT EXISTS (
                SELECT 1 FROM actor_grants
                WHERE character_id = :character AND channel_id = :channel
                    AND :conversation = ANY(conversation_ids)
                    AND 'channel.outbound' = ANY(capabilities)
            )
        """),
            {"character": tx.character, "channel": channel, "conversation": conversation},
        ).scalar_one()

    @staticmethod
    def permits_proactive(tx: RuntimeTransaction, channel_id: str) -> bool:
        # 使用手动路由的旧连接器继续执行自身的主动发件许可。有目录的账号由核心再次校验。
        result = tx.connection.execute(
            text("""
            SELECT allow_proactive FROM channel_accounts
            WHERE character_id=:character AND channel_id=:channel
            """),
            {"character": tx.character, "channel": channel_id},
        ).scalar_one_or_none()
        return result is not False

    def enqueue(
        self,
        tx: RuntimeTransaction,
        *,
        channel_id: str,
        conversation_id: str,
        idempotency_key: str,
        content: dict,
        expires_at: datetime,
        reply_to_platform_message_id: str | None = None,
        memory_binding: BoundMemory | None = None,
    ) -> dict:
        """Queue intent in the same transaction as the source activity."""
        if (
            not idempotency_key
            or len(idempotency_key.encode()) > 512
            or not accepts_schema("MessageContent", content)
            or not (content["text"] or content["media_refs"])
        ):
            raise ApplicationError(422, "invalid_request")
        binding = asdict(memory_binding) if memory_binding is not None else None
        if binding is not None and binding["cue"] is None:
            # 旧草稿没有来信引用字段，保持其幂等比较结果。
            del binding["cue"]
        binding = json.loads(json_value(binding)) if binding is not None else None
        if binding is not None and (
            memory_binding.purpose != DRAFT_PURPOSE
            or (
                memory_binding.scope.character_id,
                memory_binding.scope.channel_id,
                memory_binding.scope.conversation_id,
            )
            != (tx.character, channel_id, conversation_id)
        ):
            raise ApplicationError(422, "delivery_source_invalid")
        intent = {
            "channel_id": channel_id,
            "conversation_id": conversation_id,
            "content": content,
            "reply_to_platform_message_id": reply_to_platform_message_id,
            "memory_binding": binding,
            "expires_at": expires_at,
        }
        existing = (
            tx.connection.execute(
                text("""
            SELECT * FROM deliveries
            WHERE character_id = :character AND idempotency_key = :key
        """),
                {"character": tx.character, "key": idempotency_key},
            )
            .mappings()
            .one_or_none()
        )
        if existing is not None:
            if any(existing[key] != value for key, value in intent.items()):
                raise ApplicationError(409, "idempotency_key_conflict")
            return delivery_view(existing)
        if expires_at <= tx.now:
            raise ApplicationError(422, "delivery_expired")
        if reply_to_platform_message_id is None and not self.permits_proactive(tx, channel_id):
            raise ApplicationError(403, "delivery_proactive_disabled")
        if not self.has_target_sender(tx, channel_id, conversation_id):
            raise ApplicationError(404, "not_found")
        row = (
            tx.connection.execute(
                text("""
            INSERT INTO deliveries (
                character_id, delivery_id, channel_id, conversation_id, idempotency_key,
                content, reply_to_platform_message_id, memory_binding, created_at, updated_at, expires_at
            ) VALUES (
                :character, :delivery, :channel_id, :conversation_id, :key,
                CAST(:content AS jsonb), :reply_to_platform_message_id,
                CAST(:memory_binding AS jsonb), :now, :now, :expires_at
            ) RETURNING *
        """),
                {
                    **intent,
                    "character": tx.character,
                    "delivery": uuid4().hex,
                    "key": idempotency_key,
                    "content": json_value(content),
                    "memory_binding": json_value(binding),
                    "now": tx.now,
                },
            )
            .mappings()
            .one()
        )
        emit_delivery(tx, row)
        return delivery_view(row)

    @staticmethod
    def transition(tx: RuntimeTransaction, row, **changes):
        if not any(row[key] != value for key, value in changes.items()):
            return row
        # Only code-owned column names supplied by state-machine call sites reach this query.
        updates = ", ".join(f"{field} = :{field}" for field in changes)
        current = (
            tx.connection.execute(
                text(f"""
            UPDATE deliveries SET {updates}, updated_at = :now,
                delivery_revision = delivery_revision + 1
            WHERE character_id = :character AND delivery_id = :delivery
            RETURNING *
        """),
                {
                    "character": tx.character,
                    "delivery": row["delivery_id"],
                    "now": tx.now,
                    **changes,
                },
            )
            .mappings()
            .one()
        )
        emit_delivery(tx, current)
        return current

    def advance(self, tx: RuntimeTransaction, now: datetime, channel: str | None = None) -> None:
        """Retire expired permits and escalate uncertain attempts without resending."""
        generation = tx.connection.execute(
            text("""
            SELECT dispatch_generation FROM characters WHERE character_id = :character
        """),
            {"character": tx.character},
        ).scalar_one()
        active = tx.connection.execute(
            text("""
            SELECT d.*, a.lease_until, a.dispatch_by_at, a.dispatch_generation, a.channel_generation,
                a.scope_revision AS attempt_revision, g.scope_revision AS current_scope_revision,
                COALESCE(c.generation, 0) AS current_channel_generation
            FROM deliveries d
            LEFT JOIN delivery_attempts a ON a.character_id = d.character_id
                AND a.delivery_id = d.delivery_id AND a.lease_id = d.active_lease_id
            LEFT JOIN actor_grants g ON g.character_id = a.character_id AND g.subject_id = a.subject_id
            LEFT JOIN delivery_channels c ON c.character_id = d.character_id AND c.channel_id = d.channel_id
            WHERE d.character_id = :character
              AND (CAST(:channel AS text) IS NULL OR d.channel_id = :channel)
              AND (
                (d.status = 'queued' AND d.expires_at <= :now)
                OR d.status IN ('leased','in_flight')
                OR (d.reconciliation_status = 'pending' AND d.review_at <= :now)
              )
        """),
            {"character": tx.character, "now": now, "channel": channel},
        ).mappings()
        for row in active:
            status = row["status"]
            if status in ("queued", "leased") and row["expires_at"] <= now:
                self.transition(tx, row, status="expired", active_lease_id=None)
            elif status == "leased" and (
                row["lease_until"] <= now
                or not ready(tx, now)
                or row["dispatch_generation"] != generation
                or row["channel_generation"] != row["current_channel_generation"]
                or row["attempt_revision"] != row["current_scope_revision"]
            ):
                self.transition(tx, row, status="queued", active_lease_id=None)
            elif status == "in_flight" and row["dispatch_by_at"] <= now:
                review_at = row["dispatch_by_at"] + REVIEW_DELAY
                reconciliation = (
                    "operator_review"
                    if review_at <= now or row["reconciliation_status"] == "operator_review"
                    else "pending"
                )
                self.transition(
                    tx,
                    row,
                    status="unknown",
                    reconciliation_status=reconciliation,
                    review_at=review_at,
                )
            elif row["reconciliation_status"] == "pending" and row["review_at"] <= now:
                self.transition(tx, row, reconciliation_status="operator_review")

    def claim(self, character: str, subject: str, channel: str, limit: int, now: datetime) -> dict:
        with self.engine.begin() as connection:
            tx = RuntimeTransaction(connection, character, now)
            grant = self.repository.get_grant(connection, character, subject, "channel.outbound")
            if channel != grant["channel_id"]:
                raise ApplicationError(404, "not_found")
            enabled, channel_generation = self.channel_state(tx, channel)
            self.advance(tx, now, channel)
            if not enabled or not ready(tx, now):
                return {"deliveries": []}
            queued = (
                connection.execute(
                    text("""
                SELECT * FROM deliveries
                WHERE character_id = :character AND channel_id = :channel AND status = 'queued'
                    AND expires_at > :now AND conversation_id = ANY(CAST(:conversations AS text[]))
                ORDER BY delivery_order LIMIT :limit
            """),
                    {
                        "character": character,
                        "channel": channel,
                        "now": now,
                        "limit": limit,
                        "conversations": grant["conversation_ids"],
                    },
                )
                .mappings()
                .all()
            )
            result = []
            proactive = not queued or self.permits_proactive(tx, channel)
            for row in queued:
                # 先验证再把正文交给适配器。领取后到开始发送之间还会再次验证。
                if (
                    not proactive and row["reply_to_platform_message_id"] is None
                ) or not bound_sources_are_current(tx, row, now):
                    self.transition(tx, row, status="revoked", active_lease_id=None)
                    continue
                lease_id = uuid4().hex
                lease_until = min(now + LEASE_DURATION, row["expires_at"])
                connection.execute(
                    text("""
                    INSERT INTO delivery_attempts (
                        character_id, delivery_id, lease_id, subject_id, scope_revision,
                        dispatch_generation, channel_generation, lease_until
                    ) VALUES (:character, :delivery, :lease, :subject, :revision,
                        :generation, :channel_generation, :until)
                """),
                    {
                        "character": character,
                        "delivery": row["delivery_id"],
                        "lease": lease_id,
                        "subject": subject,
                        "revision": grant["scope_revision"],
                        "generation": tx.state["dispatch_generation"],
                        "channel_generation": channel_generation,
                        "until": lease_until,
                    },
                )
                self.transition(tx, row, status="leased", active_lease_id=lease_id)
                view = {
                    key: row[key]
                    for key in (
                        "delivery_id",
                        "channel_id",
                        "conversation_id",
                        "content",
                        "idempotency_key",
                    )
                }
                view.update(
                    lease_id=lease_id,
                    lease_until=utc_text(lease_until),
                    expires_at=utc_text(row["expires_at"]),
                )
                if row["reply_to_platform_message_id"] is not None:
                    view["reply_to_platform_message_id"] = row["reply_to_platform_message_id"]
                result.append(view)
            return {"deliveries": result}

    @staticmethod
    def attempt(tx: RuntimeTransaction, row, lease_id: str):
        return (
            tx.connection.execute(
                text("""
            SELECT * FROM delivery_attempts
            WHERE character_id = :character AND delivery_id = :delivery AND lease_id = :lease
        """),
                {"character": tx.character, "delivery": row["delivery_id"], "lease": lease_id},
            )
            .mappings()
            .one_or_none()
        )

    def sender_grant(self, tx: RuntimeTransaction, subject: str, row):
        grant = self.repository.get_grant(tx.connection, tx.character, subject, "channel.outbound")
        if not can_access(grant, row["channel_id"], row["conversation_id"], sender=True):
            raise ApplicationError(404, "not_found")
        return grant

    def begin(self, character: str, subject: str, delivery_id: str, lease_id: str, now: datetime):
        with self.engine.begin() as connection:
            tx = RuntimeTransaction(connection, character, now)
            row = self.get(tx, delivery_id)
            grant = self.sender_grant(tx, subject, row)
            attempt = self.attempt(tx, row, lease_id)
            enabled, generation = self.channel_state(tx, row["channel_id"])
            if (
                row["status"] != "leased"
                or lease_id != row["active_lease_id"]
                or attempt is None
                or attempt["subject_id"] != subject
                or attempt["began_at"] is not None
                or attempt["lease_until"] <= now
                or row["expires_at"] <= now
                or not ready(tx, now)
                or not enabled
                or attempt["channel_generation"] != generation
                or attempt["dispatch_generation"] != tx.state["dispatch_generation"]
                or attempt["scope_revision"] != grant["scope_revision"]
            ):
                raise ApplicationError(409, "lease_conflict")
            if row["reply_to_platform_message_id"] is None and not self.permits_proactive(
                tx, row["channel_id"]
            ):
                raise ApplicationError(409, "delivery_proactive_disabled")
            if not bound_sources_are_current(tx, row, now):
                if not row["idempotency_key"].startswith(SOCIAL_AGENDA_PREFIX):
                    raise ApplicationError(409, "delivery_source_invalid")
                # 把撤回状态提交后才报错，存档不会继续显示已失效的主动发言租约。
                self.transition(tx, row, status="revoked", active_lease_id=None)
            else:
                deadline = min(
                    now + DISPATCH_DURATION,
                    attempt["lease_until"],
                    row["expires_at"],
                    tx.state["runtime_lease_until"],
                )
                connection.execute(
                    text("""
                    UPDATE delivery_attempts SET began_at = :now, dispatch_by_at = :deadline
                    WHERE character_id = :character AND delivery_id = :delivery AND lease_id = :lease
                """),
                    {
                        "character": character,
                        "delivery": delivery_id,
                        "lease": lease_id,
                        "now": now,
                        "deadline": deadline,
                    },
                )
                self.transition(tx, row, status="in_flight")
                return {
                    "delivery_id": delivery_id,
                    "status": "in_flight",
                    "dispatch_by_at": utc_text(deadline),
                }
        raise ApplicationError(409, "delivery_source_invalid")

    def revoke(self, character: str, subject: str, delivery_id: str, now: datetime):
        with self.engine.begin() as connection:
            tx = RuntimeTransaction(connection, character, now)
            grant = self.repository.get_grant(connection, character, subject, "character.control")
            row = self.get(tx, delivery_id)
            if not can_access(grant, row["channel_id"], row["conversation_id"]):
                raise ApplicationError(404, "not_found")
            if row["status"] == "revoked":
                return {"delivery_id": delivery_id, "status": "revoked"}
            if row["status"] not in ("queued", "leased") or row["expires_at"] <= now:
                code = (
                    "delivery_expired"
                    if row["status"] in ("queued", "leased", "expired")
                    else "delivery_already_started"
                )
                raise ApplicationError(409, code)
            self.transition(tx, row, status="revoked", active_lease_id=None)
            return {"delivery_id": delivery_id, "status": "revoked"}

    def receipt(
        self, character: str, subject: str, delivery_id: str, payload: dict, now: datetime
    ) -> dict:
        with self.engine.begin() as connection:
            tx = RuntimeTransaction(connection, character, now)
            row = self.get(tx, delivery_id)
            self.sender_grant(tx, subject, row)
            attempt = self.attempt(tx, row, payload["lease_id"])
            if attempt is None or attempt["subject_id"] != subject or attempt["began_at"] is None:
                raise ApplicationError(409, "lease_conflict")
            payload = {
                key: payload[key]
                for key in (
                    "lease_id",
                    "receipt_id",
                    "status",
                    "occurred_at",
                    "platform_message_id",
                    "error_code",
                )
                if key in payload
            }
            payload["occurred_at"] = utc_text(datetime.fromisoformat(payload["occurred_at"]))
            fields = {
                "character": character,
                "delivery": delivery_id,
                "channel": row["channel_id"],
                "receipt": payload["receipt_id"],
                "lease": payload["lease_id"],
            }
            old = connection.execute(
                text("""
                SELECT payload FROM delivery_receipts
                WHERE character_id = :character AND delivery_id = :delivery AND channel_id = :channel
                    AND receipt_id = :receipt
            """),
                fields,
            ).scalar_one_or_none()
            if old is not None and old != payload:
                raise ApplicationError(409, "idempotency_conflict")
            if old is None:
                connection.execute(
                    text("""
                    INSERT INTO delivery_receipts (
                        character_id, delivery_id, channel_id, receipt_id, lease_id, payload, recorded_at
                    ) VALUES (:character, :delivery, :channel, :receipt, :lease, CAST(:payload AS jsonb), :now)
                """),
                    {**fields, "payload": json_value(payload), "now": now},
                )
                row = self.apply_receipt(tx, row, payload, now)
            result = {
                key: row[key]
                for key in ("delivery_id", "status", "reconciliation_status", "delivery_revision")
            }
            return {**result, "duplicate": old is not None}

    def apply_receipt(self, tx: RuntimeTransaction, row, payload: dict, now: datetime):
        status = payload["status"]
        current_status = row["status"]
        active = payload["lease_id"] == row["active_lease_id"]
        platform_id = payload.get("platform_message_id")
        accepted_id = row["accepted_platform_message_id"]
        verified = status in ("submitted", "delivered") and bool(platform_id)
        reconciliation = row["reconciliation_status"]
        if verified and accepted_id is not None and accepted_id != platform_id:
            return self.transition(tx, row, reconciliation_status="operator_review")
        if verified:
            if row["idempotency_key"].startswith(CHANNEL_EVIDENCE_PREFIX):
                mark_reported(tx, row["delivery_id"], now)
            next_status = "delivered" if "delivered" in (status, current_status) else "submitted"
            # A verified old result closes the resend path. Two possibly active sends need review.
            concurrent_start = not active and current_status == "in_flight"
            if concurrent_start:
                reconciliation = "operator_review"
            elif status == "delivered":
                reconciliation = "none"
            return self.transition(
                tx,
                row,
                status=next_status,
                accepted_platform_message_id=platform_id,
                reconciliation_status=reconciliation,
                review_at=row["review_at"] if reconciliation != "none" else None,
            )
        if not active or current_status == "delivered":
            return row
        if current_status != "submitted":
            # A negative connector result alone is not independent proof of nondispatch.
            current_status = "failed" if status == "failed" else "unknown"
        return self.transition(
            tx,
            row,
            status=current_status,
            reconciliation_status=reconciliation
            if reconciliation == "operator_review"
            else "pending",
            review_at=row["review_at"] or (now + REVIEW_DELAY),
        )

    def record_verified_nondispatch(
        self,
        tx: RuntimeTransaction,
        *,
        delivery_id: str,
        lease_id: str,
        kind: str,
        provenance: str,
    ) -> str:
        """Internal verifier only. HTTP receipt and reconciliation requests cannot mint proof."""
        row = self.get(tx, delivery_id)
        attempt = self.attempt(tx, row, lease_id)
        if (
            kind not in VERIFIED_PROOF_KINDS
            or not provenance.strip()
            or attempt is None
            or attempt["began_at"] is None
        ):
            raise ApplicationError(422, "delivery_evidence_unverified")
        reference = uuid4().hex
        tx.connection.execute(
            text("""
            INSERT INTO delivery_evidence (
                character_id, delivery_id, evidence_ref, lease_id, kind, provenance, verified_at
            ) VALUES (:character, :delivery, :ref, :lease, :kind, :provenance, :now)
        """),
            {
                "character": tx.character,
                "delivery": delivery_id,
                "ref": reference,
                "lease": lease_id,
                "kind": kind,
                "provenance": provenance,
                "now": tx.now,
            },
        )
        return reference

    def reconcile(
        self, character: str, subject: str, delivery_id: str, key: str, payload: dict, now: datetime
    ) -> dict:
        with self.engine.begin() as connection:
            tx = RuntimeTransaction(connection, character, now)
            grant = self.repository.get_grant(connection, character, subject, "character.admin")
            row = self.get(tx, delivery_id)
            if not can_access(grant, row["channel_id"], row["conversation_id"]):
                raise ApplicationError(404, "not_found")
            fields = {
                "character": character,
                "subject": subject,
                "key": key,
                "delivery": delivery_id,
            }
            earlier = (
                connection.execute(
                    text("""
                SELECT delivery_id, payload, result FROM delivery_reviews
                WHERE character_id = :character AND subject_id = :subject AND idempotency_key = :key
            """),
                    fields,
                )
                .mappings()
                .one_or_none()
            )
            if earlier is not None:
                if earlier["delivery_id"] != delivery_id or earlier["payload"] != payload:
                    raise ApplicationError(409, "idempotency_key_conflict")
                return earlier["result"]
            if row["delivery_revision"] != payload["expected_delivery_revision"]:
                raise ApplicationError(409, "delivery_revision_conflict")
            if payload["action"] == "keep_under_review":
                if row["status"] not in ("submitted", "in_flight", "unknown", "failed"):
                    raise ApplicationError(409, "delivery_requeue_unavailable")
                row = self.transition(tx, row, reconciliation_status="operator_review")
            else:
                row = self.requeue_verified(tx, row, payload["evidence_ref"], now)
            result = delivery_view(row)
            connection.execute(
                text("""
                INSERT INTO delivery_reviews (
                    character_id, subject_id, idempotency_key, delivery_id, payload, result
                ) VALUES (:character, :subject, :key, :delivery, CAST(:payload AS jsonb), CAST(:result AS jsonb))
            """),
                {**fields, "payload": json_value(payload), "result": json_value(result)},
            )
            return result

    def requeue_verified(self, tx: RuntimeTransaction, row, evidence_ref: str, now: datetime):
        verified = tx.connection.execute(
            text("""
            SELECT EXISTS (
                SELECT 1 FROM delivery_evidence
                WHERE character_id = :character AND delivery_id = :delivery
                    AND evidence_ref = :ref AND lease_id = :lease
            )
        """),
            {
                "character": tx.character,
                "delivery": row["delivery_id"],
                "ref": evidence_ref,
                "lease": row["active_lease_id"],
            },
        ).scalar_one()
        enabled, _ = self.channel_state(tx, row["channel_id"])
        if (
            row["accepted_platform_message_id"] is not None
            or row["status"] not in ("unknown", "failed", "in_flight")
            or row["expires_at"] <= now
            or not enabled
            or not self.has_target_sender(tx, row["channel_id"], row["conversation_id"])
            or not bound_sources_are_current(tx, row, now)
        ):
            raise ApplicationError(409, "delivery_requeue_unavailable")
        if not verified:
            raise ApplicationError(422, "delivery_evidence_unverified")
        attempt = self.attempt(tx, row, row["active_lease_id"])
        if attempt["dispatch_by_at"] > now:
            # The one-time permit remains valid even after a connector reports a failure.
            raise ApplicationError(409, "delivery_requeue_unavailable")
        return self.transition(
            tx,
            row,
            status="queued",
            active_lease_id=None,
            reconciliation_status="none",
            review_at=None,
        )

    def detail(self, character: str, subject: str, delivery_id: str) -> dict:
        with self.repository.read() as connection:
            grant = self.repository.get_grant(connection, character, subject, "character.read")
            row = (
                connection.execute(
                    text("""
                SELECT * FROM deliveries WHERE character_id = :character AND delivery_id = :delivery
            """),
                    {"character": character, "delivery": delivery_id},
                )
                .mappings()
                .one_or_none()
            )
            if row is None or not can_access(grant, row["channel_id"], row["conversation_id"]):
                raise ApplicationError(404, "not_found")
            result = delivery_view(row)
            if "character.admin" in grant["capabilities"]:
                result["verified_evidence_refs"] = list(
                    connection.execute(
                        text("""
                    SELECT evidence_ref FROM delivery_evidence
                    WHERE character_id = :character AND delivery_id = :delivery AND lease_id = :lease
                    ORDER BY verified_at, evidence_ref
                """),
                        {
                            "character": character,
                            "delivery": delivery_id,
                            "lease": row["active_lease_id"],
                        },
                    ).scalars()
                )
            return result

    def list(
        self,
        character: str,
        subject: str,
        reconciliation: str | None,
        cursor: str | None,
        limit: int,
        now: datetime,
    ) -> dict:
        if self.cursor_codec is None:
            raise RuntimeError("A cursor codec is required for public delivery reads")
        with self.repository.read() as connection:
            grant = self.repository.get_grant(connection, character, subject, "character.read")
            scope = CursorScope(
                subject,
                json.dumps(["deliveries", character, reconciliation]),
                grant["scope_revision"],
            )
            position = self.cursor_codec.decode(cursor, scope, now) if cursor is not None else 0
            if position is None:
                raise ApplicationError(409, "delivery_cursor_scope_changed")
            rows = (
                connection.execute(
                    text("""
                SELECT * FROM deliveries
                WHERE character_id = :character AND delivery_order > :after
                    AND (CAST(:filter AS text) IS NULL OR reconciliation_status = :filter)
                    AND (:read_all OR (
                        channel_id = :channel AND conversation_id = ANY(CAST(:conversations AS text[]))
                    ))
                ORDER BY delivery_order LIMIT :limit
            """),
                    {
                        "character": character,
                        "after": position,
                        "limit": limit + 1,
                        "filter": reconciliation,
                        "read_all": grant["read_all"],
                        "channel": grant["channel_id"],
                        "conversations": grant["conversation_ids"],
                    },
                )
                .mappings()
                .all()
            )
            has_more = len(rows) > limit
            views = [delivery_view(row) for row in rows[:limit]]
            next_cursor = (
                self.cursor_codec.encode(scope, rows[limit - 1]["delivery_order"], now)
                if has_more
                else None
            )
            return {"deliveries": views, "next_cursor": next_cursor, "has_more": has_more}
