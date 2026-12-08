"""推进房间、认知与合成会话的单次运行事务。"""

from datetime import timedelta
from hashlib import sha256
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import text

from digital_life.adapters.models.mock import BudgetedMockModel
from digital_life.adapters.models.policy import LOCAL_ACK
from digital_life.adapters.storage.channel_evidence import (
    CHANNEL_EVIDENCE_PREFIX,
    ChannelEvidenceRef,
    answer_connection_question,
    bind_channel_evidence,
)
from digital_life.adapters.storage.outbox import DRAFT_PURPOSE, Outbox
from digital_life.cognition.life_actions import LifeActions
from digital_life.cognition.motivation import (
    GOAL_TITLES,
    PERSONAL_RECALL,
    Motivation,
    read_motivation,
)
from digital_life.cognition.persona import Persona
from digital_life.cognition.policy import SocialTarget
from digital_life.cognition.runtime import advance_cognition, choose_room_activity
from digital_life.cognition.social import advance_social
from digital_life.config import (
    FIXTURE_CHANNEL,
    FIXTURE_DESKTOP,
    FIXTURE_DESKTOP_PRIVATE,
    FIXTURE_GROUP,
    FIXTURE_OWNER,
    FIXTURE_PRIVATE,
    FIXTURE_TELEGRAM,
    FIXTURE_TELEGRAM_GROUP,
    FIXTURE_TELEGRAM_PRIVATE,
)
from digital_life.errors import ApplicationError
from digital_life.memory.behavior import scoped_preference
from digital_life.memory.language import PREFERENCES, preference_query
from digital_life.memory.recall import attachment_recall_cue, is_resume_cue, recall_project
from digital_life.memory.store import MemoryStore
from digital_life.memory.types import BoundMemory, MemoryCue, MemoryReference, MemoryScope
from digital_life.plugins.scene_objects import BUILTIN_OBJECTS
from digital_life.plugins.scenes import read_locations
from digital_life.runtime.project_review import (
    OWNER_VISITOR,
    advance_project_review,
    queue_review,
    requested_review,
)
from digital_life.runtime.store import RuntimeTransaction
from digital_life.world.locations import Locations
from digital_life.world.policy import sleep_period
from digital_life.world.room import advance_room

INCOMING_WINDOW = timedelta(minutes=3)
MAX_CUE_CHARS = 480
PERSONAL_QUESTIONS = ("你刚才做了什么", "你今天做了什么", "你在忙什么", "你刚才在做什么")


def conversation_targets(
    tx: RuntimeTransaction, *, simulated_social: bool, deferred: bool = False
) -> tuple[SocialTarget, ...]:
    quiet = not 7 <= tx.now.astimezone(ZoneInfo(tx.state["world_timezone"])).hour < 23
    rows = tx.connection.execute(
        text("""
        WITH latest AS (
            SELECT DISTINCT ON (e.channel_id, e.conversation_id)
                e.character_id, e.channel_id, e.conversation_id, e.sequence, e.event_id, e.recorded_at,
                a.allow_proactive
            FROM events e LEFT JOIN memory_sources m USING (character_id, event_id)
            LEFT JOIN channel_accounts a ON a.character_id=e.character_id AND a.channel_id=e.channel_id
            WHERE e.character_id = :character AND e.type = 'message.received'
              AND e.data->>'kind' IN ('created', 'edited')
              AND m.deleted_at IS NULL AND m.raw_pruned_at IS NULL
              AND (a.channel_id IS NOT NULL OR (:simulated AND (
                (e.channel_id = :onebot AND e.conversation_id = ANY(CAST(:onebot_chats AS text[])))
                OR (e.channel_id = :telegram AND e.conversation_id = ANY(CAST(:telegram_chats AS text[])))
                OR (e.channel_id = :desktop AND e.conversation_id = :desktop_conversation)
              )))
              AND e.recorded_at BETWEEN :recent AND :now
              AND EXISTS (
                  SELECT 1 FROM actor_grants g WHERE g.character_id = e.character_id
                    AND g.channel_id = e.channel_id AND e.conversation_id = ANY(g.conversation_ids)
                    AND 'channel.outbound' = ANY(g.capabilities)
              )
              AND NOT EXISTS (
                  SELECT 1 FROM delivery_channels c WHERE c.character_id = e.character_id
                    AND c.channel_id = e.channel_id AND NOT c.enabled
              )
            ORDER BY e.channel_id, e.conversation_id, e.sequence DESC
        )
        SELECT e.channel_id, e.conversation_id, e.recorded_at AS heard_at, e.sequence, e.event_id, e.allow_proactive,
               NOT EXISTS (
                 SELECT 1 FROM deliveries d WHERE d.character_id=e.character_id AND (
                   d.idempotency_key IN ('fixture-reply:' || e.event_id,
                       'channel-evidence:reply:' || e.event_id, 'project-review:' || e.event_id)
                   OR (:deferred AND d.channel_id=e.channel_id AND d.conversation_id=e.conversation_id
                       AND d.reply_to_platform_message_id=(
                           SELECT payload->>'platform_message_id' FROM inbox WHERE event_id=e.event_id
                       ))
                 )
               ) AS unanswered,
               (SELECT MAX(d.created_at) FROM deliveries d WHERE d.character_id = e.character_id
                AND d.channel_id = e.channel_id AND d.conversation_id = e.conversation_id) AS last_sent,
               (SELECT COUNT(*) FROM deliveries d WHERE d.character_id = e.character_id
                AND d.channel_id = e.channel_id AND d.conversation_id = e.conversation_id
                AND d.created_at >= :last_day) AS daily_attempts
        FROM latest e
        """),
        {
            "character": tx.character,
            "now": tx.now,
            "recent": tx.now - timedelta(hours=12 if deferred else 3),
            "deferred": deferred,
            "last_day": tx.now - timedelta(days=1),
            "simulated": simulated_social,
            "onebot": FIXTURE_CHANNEL,
            "onebot_chats": [FIXTURE_GROUP, FIXTURE_PRIVATE],
            "telegram": FIXTURE_TELEGRAM,
            "telegram_chats": [FIXTURE_TELEGRAM_GROUP, FIXTURE_TELEGRAM_PRIVATE],
            "desktop": FIXTURE_DESKTOP,
            "desktop_conversation": FIXTURE_DESKTOP_PRIVATE,
        },
    ).mappings()
    targets = []
    for row in rows:
        managed_reply = row["allow_proactive"] is not None
        incoming = (
            tx.now - row["heard_at"] < INCOMING_WINDOW or (deferred and managed_reply)
        ) and (not managed_reply or row["unanswered"])
        # 已登记账号的主动发言由有出处的计划处理。旧合成回放保留原先的候选语义。
        if not incoming and managed_reply:
            continue
        targets.append(
            SocialTarget(
                row["channel_id"],
                row["conversation_id"],
                allowed=True,
                quiet_hours=quiet,
                last_sent_at=row["last_sent"],
                topic_valid_until=row["heard_at"] + timedelta(hours=3),
                recent_sends=row["daily_attempts"],
                incoming=incoming,
                has_conversation_evidence=True,
                incoming_event_id=row["event_id"] if incoming else None,
                incoming_sequence=row["sequence"] if incoming else 0,
                managed_reply=managed_reply,
            )
        )
    return tuple(targets)


def _incoming_reply(
    tx: RuntimeTransaction, target: SocialTarget, event_id: str
) -> tuple[str | None, BoundMemory, str, ChannelEvidenceRef | None]:
    # 先由社交策略选定会话，再读这一条来信。项目事实只在同一角色、渠道和会话内查找。
    source = (
        tx.connection.execute(
            text("""
        SELECT LEFT(i.payload #>> '{content,text}', :limit) AS phrase,
               i.payload->>'platform_message_id' AS message_id, i.payload->>'sender_id' AS person_id,
               COALESCE(i.payload #> '{content,attachment_names}',
                        i.payload #> '{content,media_refs}') AS media_refs
        FROM inbox i JOIN events e USING (event_id)
        WHERE i.character_id = :character AND i.channel_id = :channel
          AND e.conversation_id = :conversation AND i.event_id = :event
        """),
            {
                "character": tx.character,
                "channel": target.channel_id,
                "conversation": target.conversation_id,
                "event": event_id,
                "limit": MAX_CUE_CHARS + 1,
            },
        )
        .mappings()
        .one_or_none()
    )
    if source is None or not source["message_id"]:
        raise ApplicationError(404, "memory_source_not_found")
    phrase = source["phrase"] or ""
    scope = MemoryScope(tx.character, FIXTURE_OWNER, target.channel_id, target.conversation_id)
    person_id = source["person_id"]
    review = (
        requested_review(phrase)
        if target.channel_id == FIXTURE_DESKTOP and person_id == OWNER_VISITOR
        else None
    )
    cue = "继续上次那个" if review else phrase
    # 普通聊天按原路径应答，指向旧事的短句才查项目记忆。
    recall_cue = None
    if len(phrase) <= MAX_CUE_CHARS:
        if is_resume_cue(cue):
            recall_cue = MemoryCue(cue, person_id=person_id or "")
        elif source["media_refs"]:
            recall_cue = attachment_recall_cue(phrase, source["media_refs"], person_id or "")
    choice = recall_project(tx.connection, scope, recall_cue, tx.now) if recall_cue else None
    records = ()
    reply = LOCAL_ACK
    diagnostic = None
    if choice is not None and choice.action == "inspect_project":
        item = choice.records[0]
        records = (item.reference,)
        label = (item.project_label or item.project_id or "这项工作")[:64]
        if review and queue_review(tx, scope, item, event_id, source["message_id"], review):
            # 先持久化意图，实际执行再回复。期间改口或撤回会使旧意图失效。
            reply = None
        elif item.plan_state == "paused":
            until = (
                item.resume_at.astimezone(ZoneInfo(tx.state["world_timezone"]))
                if item.resume_at
                else None
            )
            when = until.strftime("到 %m 月 %d 日 %H:%M") if until else "，等你说恢复"
            reply = f"「{label}」第 {item.project_version} 版已经暂缓{when}。"
        elif item.plan_state == "cancelled":
            reply = f"「{label}」第 {item.project_version} 版的安排已经取消了。"
        elif recall_cue.attachment_name:
            reply = (
                f"「{label}」第 {recall_cue.project_version} 版收到了。"
                f"按上次的记录，下一步先{item.next_step}。"
            )
        else:
            reply = f"我记得「{label}」第 {item.project_version} 版的下一步是：{item.next_step}。"
            if review:
                reply += " 这次没有符合当前安排的已授权文档可供检查。"
    elif choice is not None and choice.action == "clarify":
        records = tuple(item.reference for item in choice.records)
        reply = "你说的是哪个项目、哪个版本？我想先对一下。"
    elif choice is not None:
        reply = "你指的是哪件事？给我一点线索，我再接着看。"
    elif person_id and len(phrase) <= MAX_CUE_CHARS and (dimension := preference_query(phrase)):
        item = scoped_preference(tx.connection, scope, person_id, dimension, tx.now)
        if item:
            records = (MemoryReference(item["record_id"], item["revision"]),)
            if item["category"] == "behavior":
                # 回答引用观察次数，给用户保留改口的空间。
                reply = f"我记得{item['summary']}。"
            else:
                value = PREFERENCES.get(item["fact_key"], ("", {}))[1].get(
                    item["memory_value"], item["memory_value"]
                )
                reply = f"你说过{'不再偏好' if item['plan_state'] == 'cancelled' else '更偏好'}「{value}」。"
        else:
            reply = "这点我还没记准，你指的是哪一类习惯？"
    elif (
        target.channel_id == FIXTURE_DESKTOP
        and person_id == OWNER_VISITOR
        and any(question in phrase for question in PERSONAL_QUESTIONS)
    ):
        experiences = read_motivation(tx.connection, tx.character).get("experiences", {})
        verified = [(kind, value) for kind, value in experiences.items() if kind in PERSONAL_RECALL]
        if verified:
            kind, _ = max(verified, key=lambda item: item[1]["at"])
            action = GOAL_TITLES[kind].removeprefix("想")
            reply = f"我最近{action}，已经保存了当时的进度。"
    elif target.channel_id != FIXTURE_DESKTOP or person_id == OWNER_VISITOR:
        summary, diagnostic = answer_connection_question(
            tx, target.channel_id, target.conversation_id, phrase
        )
        if summary is not None:
            reply = summary
    return (
        reply,
        MemoryStore().bind(
            tx.connection, scope, records, DRAFT_PURPOSE, tx.now, cue_event_id=event_id
        ),
        source["message_id"],
        diagnostic,
    )


def advance_life(
    tx: RuntimeTransaction,
    *,
    simulated_social: bool = False,
    cat_enabled=False,
    game_side: Literal["left", "right"] = "left",
    strategy: Literal["desire", "schedule"] = "schedule",
    persona: Persona | None = None,
) -> None:
    locations = read_locations(tx.connection, tx.character)
    motivation = planner = None
    if strategy == "desire":
        if tx.state["sleep_phase"] == "forced_sleep" and tx.state["sleep_cause"] in (
            "planned_stop",
            "unexpected_stop",
        ):
            local = tx.now.astimezone(ZoneInfo(tx.state["world_timezone"]))
            tx.sleep("sleeping" if sleep_period(local) else "awake")
        if locations is None:
            locations = Locations(
                "scenes", {"room": frozenset(BUILTIN_OBJECTS["room"]) | {"coffee_machine"}}
            )
        motivation = Motivation(tx, persona)
        incoming = tx.state["sleep_phase"] == "awake" and any(
            target.incoming
            for target in conversation_targets(tx, simulated_social=simulated_social, deferred=True)
        )
        planner = LifeActions(
            motivation,
            cat_enabled=cat_enabled,
            incoming=incoming,
            offer_chat=lambda preferred, only_agreements: advance_social(
                tx,
                incoming=incoming,
                prefers_chat=preferred,
                persona=motivation.state["persona_revision"],
                agreements_only=only_agreements,
            ),
        )
    advance_room(
        tx,
        cat_enabled=cat_enabled,
        game_side=game_side,
        locations=locations,
        dispatch=choose_room_activity,
        plan=planner.plan if planner else None,
        observe=motivation.observe if motivation else None,
    )
    if motivation:
        motivation.save()
    targets = (
        conversation_targets(tx, simulated_social=simulated_social, deferred=strategy == "desire")
        if tx.state["sleep_phase"] == "awake"
        else ()
    )
    if strategy == "desire":
        activity = tx.state.get("activity") or {}
        playing = activity.get("kind") == "game" and activity.get("status") == "running"
        targets = tuple(target for target in targets if target.incoming and not playing)
    decision = advance_cognition(
        tx,
        model=BudgetedMockModel(tx.connection, tx.character, tx.state["mode"], tx.now),
        targets=targets,
        social_only=True,
    )
    advance_project_review(tx)
    if decision is None:
        return
    if decision.action.target is not None and decision.action.kind == "chat_candidate":
        _send_chat_candidate(tx, decision.action.target)
    if strategy == "schedule":
        advance_social(tx, incoming=any(target.incoming for target in targets))


def _send_chat_candidate(tx: RuntimeTransaction, target: SocialTarget) -> None:
    try:
        diagnostic = None
        if target.incoming_event_id is not None:
            text_value, binding, reply_to, diagnostic = _incoming_reply(
                tx, target, target.incoming_event_id
            )
            if text_value is None:
                return
            # 入站事件在写入时已有稳定标识。运行器重启或重复投递时沿用同一发件键。
            key = (
                f"{CHANNEL_EVIDENCE_PREFIX}reply:{target.incoming_event_id}"
                if diagnostic is not None
                else f"fixture-reply:{target.incoming_event_id}"
            )
        else:
            window = int(tx.now.timestamp()) // 1200
            digest = sha256(f"{target.channel_id}/{target.conversation_id}/{window}".encode())
            key = f"fixture-social:{digest.hexdigest()}"
            text_value, binding, reply_to = "我刚停下来休息一会儿。你最近在忙什么？", None, None
        delivery = Outbox(tx.connection.engine).enqueue(
            tx,
            channel_id=target.channel_id,
            conversation_id=target.conversation_id,
            idempotency_key=key,
            content={"text": text_value, "media_refs": []},
            expires_at=tx.now + timedelta(minutes=2),
            memory_binding=binding,
            # 将平台消息号交给适配器区分直接应答和主动开口，不给直接应答套用主动发件许可。
            reply_to_platform_message_id=reply_to,
        )
        if diagnostic is not None:
            bind_channel_evidence(tx, delivery["delivery_id"], diagnostic)
    except ApplicationError as error:
        if error.status not in {403, 404, 409}:
            raise
