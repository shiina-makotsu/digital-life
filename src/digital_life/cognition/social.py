"""由已承诺事项、已完成活动和会话往来驱动的主动发言。"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import text

from digital_life.adapters.storage.channel_evidence import (
    CHANNEL_EVIDENCE_PREFIX,
    FRESH_FOR,
    ChannelEvidenceRef,
    bind_channel_evidence,
    connection_evidence,
    connection_summary,
    diagnostic_audience,
)
from digital_life.adapters.storage.outbox import DRAFT_PURPOSE, SOCIAL_AGENDA_PREFIX, Outbox
from digital_life.adapters.storage.personas import persona_revision
from digital_life.cognition.policy import Affect
from digital_life.config import FIXTURE_OWNER
from digital_life.contracts import BASELINE
from digital_life.errors import ApplicationError
from digital_life.memory.store import MemoryStore
from digital_life.memory.types import MemoryReference, MemoryScope
from digital_life.runtime.store import RuntimeTransaction

POLICY = BASELINE["social_agenda"]
CONTACT_WINDOW = timedelta(days=POLICY["contact_window_days"])
ACTIVITY_WINDOW = timedelta(hours=POLICY["activity_window_hours"])
AGREEMENT_WINDOW = timedelta(hours=POLICY["agreement_window_hours"])
RELATIONSHIP_DELAY = timedelta(hours=POLICY["relationship_delay_hours"])
ROLE_COOLDOWN = timedelta(hours=POLICY["role_cooldown_hours"])
CONVERSATION_COOLDOWN = timedelta(hours=POLICY["conversation_cooldown_hours"])
DIRECT_COOLDOWN = timedelta(minutes=POLICY["direct_cooldown_minutes"])
REEVALUATE = timedelta(minutes=15)
MAX_PER_DAY = POLICY["max_per_day"]
BUSY_ACTIVITIES = {"draft", "game", "gaming", "cook", "prepare_noodles", "eat_meal", "eat_noodles"}
SHAREABLE = {
    "clean": "刚收拾完桌子，终于有空歇一歇了。",
    "read": "刚读完一小段书，出来透口气。你最近有读到什么喜欢的吗？",
    "craft": "手头的手工刚做完一小步，想歇一会儿。",
    "drink_tea": "刚喝完一杯茶，趁这会儿空下来跟你打个招呼。",
    "draft": "刚给手头的项目留了个进度，出来歇一会儿。",
}


@dataclass(frozen=True)
class Contact:
    channel_id: str
    conversation_id: str
    kind: str
    event_id: str
    heard_at: datetime
    days: int
    permission_revision: int


def _zone(tx: RuntimeTransaction) -> ZoneInfo:
    return ZoneInfo(tx.state["world_timezone"])


def _quiet_until(tx: RuntimeTransaction) -> datetime | None:
    local = tx.now.astimezone(_zone(tx))
    start, end = POLICY["quiet_from_hour"], POLICY["quiet_until_hour"]
    if end <= local.hour < start:
        return None
    date = local.date() + timedelta(days=local.hour >= start)
    return datetime.combine(date, time(end), local.tzinfo)


def _contact_params(tx, row):
    return {
        "character": tx.character,
        "channel": row["channel_id"],
        "conversation": row["conversation_id"],
        "contact": row["contact_event_id"],
        "now": tx.now,
        "since": tx.now - CONTACT_WINDOW,
    }


def _contacts(tx: RuntimeTransaction) -> list[Contact]:
    rows = tx.connection.execute(
        text("""
        WITH permitted AS (
            SELECT c.channel_id,c.conversation_id,c.kind,g.scope_revision AS permission_revision
            FROM channel_conversations c JOIN channel_accounts a USING (character_id,channel_id)
            JOIN actor_grants g ON g.character_id=a.character_id AND g.subject_id=a.connector_subject
            LEFT JOIN delivery_channels d ON d.character_id=a.character_id AND d.channel_id=a.channel_id
            WHERE a.character_id=:character AND a.allow_proactive AND COALESCE(d.enabled,true)
              AND g.channel_id=c.channel_id AND 'channel.outbound'=ANY(g.capabilities)
              AND c.conversation_id=ANY(g.conversation_ids)
              AND (c.kind IN ('group','private') OR (a.platform='discord' AND c.kind='channel'))
        ), history AS (
            SELECT p.channel_id,p.conversation_id,p.kind,p.permission_revision,e.event_id,e.recorded_at,e.sequence,
              DENSE_RANK() OVER (
                PARTITION BY p.channel_id,p.conversation_id ORDER BY (e.recorded_at AT TIME ZONE :zone)::date
              ) AS day_number
            FROM permitted p JOIN events e ON e.character_id=:character
              AND e.channel_id=p.channel_id AND e.conversation_id=p.conversation_id
            LEFT JOIN memory_sources m ON m.event_id=e.event_id
            WHERE e.type='message.received' AND e.data->>'kind' IN ('created','edited')
              AND e.recorded_at BETWEEN :since AND :now AND m.deleted_at IS NULL
              AND m.raw_pruned_at IS NULL
        ), latest AS (
            SELECT DISTINCT ON (channel_id,conversation_id) channel_id,conversation_id,kind,event_id,
              recorded_at AS heard_at,day_number AS days,permission_revision
            FROM history ORDER BY channel_id,conversation_id,recorded_at DESC,sequence DESC
        )
        SELECT * FROM latest ORDER BY heard_at DESC,channel_id,conversation_id LIMIT 40
    """),
        {
            "character": tx.character,
            "zone": tx.state["world_timezone"],
            "now": tx.now,
            "since": tx.now - CONTACT_WINDOW,
        },
    ).mappings()
    return [Contact(**row) for row in rows]


def _add(tx, target, kind, key, ready, expires, *, event_id=None, memory=None):
    if expires <= tx.now:
        return
    # 每条计划只归一个会话。活跃会话更多，也不会把一次活动广播给所有群。
    tx.connection.execute(
        text("""
        INSERT INTO social_agenda (
          character_id,agenda_id,topic_key,channel_id,conversation_id,kind,evidence_event_id,
          contact_event_id,memory_record_id,memory_revision,status,reason,ready_at,expires_at,
          created_at,changed_at,permission_revision
        ) VALUES (
          :character,:agenda,:key,:channel,:conversation,:kind,:event,:contact,:record,
          :memory_revision,'waiting','awaiting_time',:ready,:expires,:now,:now,:permission_revision
        )
        ON CONFLICT (character_id,topic_key) DO NOTHING
    """),
        {
            "character": tx.character,
            "agenda": uuid4().hex,
            "key": key,
            "channel": target.channel_id,
            "conversation": target.conversation_id,
            "kind": kind,
            "event": event_id,
            "contact": target.event_id,
            "permission_revision": target.permission_revision,
            "record": memory and memory["record_id"],
            "memory_revision": memory and memory["revision"],
            "ready": ready,
            "expires": expires,
            "now": tx.now,
        },
    )


def _discover(tx, contacts, affect):
    routes = {(item.channel_id, item.conversation_id): item for item in contacts}
    # 已明确约定的日期来自记忆修订。普通待办和随口说想做某事，不会自动成为提醒。
    agreements = (
        tx.connection.execute(
            text("""
        SELECT r.record_id,r.revision,r.channel_id,r.conversation_id,r.resume_at
        FROM memory_records r WHERE r.character_id=:character AND r.category='project'
          AND r.plan_state='paused' AND r.resume_at>:since AND r.resume_at<=:ahead
          AND r.valid_until IS NULL AND r.deleted_at IS NULL
          AND NOT EXISTS (
            SELECT 1 FROM social_agenda a
            WHERE a.character_id=r.character_id AND a.topic_key='agreement:' || r.record_id
          )
        ORDER BY r.resume_at,r.channel_id,r.conversation_id,r.evidence_at,r.project_id LIMIT 30
    """),
            {
                "character": tx.character,
                "since": tx.now - AGREEMENT_WINDOW,
                "ahead": tx.now + CONTACT_WINDOW,
            },
        )
        .mappings()
        .all()
    )
    for item in agreements:
        if target := routes.get((item["channel_id"], item["conversation_id"])):
            _add(
                tx,
                target,
                "agreement",
                "agreement:" + item["record_id"],
                item["resume_at"],
                item["resume_at"] + AGREEMENT_WINDOW,
                memory=item,
            )

    # 没有完成事件就没有可以分享的事实。只使用通用活动描述，不把项目材料带进其他会话。
    activity = (
        tx.connection.execute(
            text("""
        SELECT e.event_id,e.recorded_at,e.data->>'kind' AS kind
        FROM events e JOIN room_activities r ON r.character_id=e.character_id
          AND r.activity_id=e.data->>'activity_id' AND r.status='completed'
        WHERE e.character_id=:character AND e.type='activity.changed' AND e.source='runtime'
          AND e.data->>'status'='completed' AND e.data->>'kind'=ANY(CAST(:kinds AS text[]))
          AND e.recorded_at BETWEEN :since AND :now
          AND NOT EXISTS (
            SELECT 1 FROM social_agenda a
            WHERE a.character_id=e.character_id AND a.topic_key='activity:' || e.event_id
          )
        ORDER BY e.sequence DESC LIMIT 1
    """),
            {
                "character": tx.character,
                "kinds": list(SHAREABLE),
                "since": tx.now - ACTIVITY_WINDOW,
                "now": tx.now,
            },
        )
        .mappings()
        .one_or_none()
    )
    if activity:
        _add(
            tx,
            contacts[0],
            "activity",
            "activity:" + activity["event_id"],
            tx.now,
            activity["recorded_at"] + ACTIVITY_WINDOW,
            event_id=activity["event_id"],
        )

    if affect.boredom >= 0.55:
        # 单次新来信不等同于熟悉。先找已有多日往来的会话，再看当前够不够空闲。
        familiar = next(
            (
                c
                for c in contacts
                if c.days >= POLICY["relationship_min_days"]
                and tx.now - c.heard_at >= RELATIONSHIP_DELAY
            ),
            None,
        )
        if familiar:
            _add(
                tx,
                familiar,
                "relationship",
                "relationship:" + familiar.event_id,
                tx.now,
                familiar.heard_at + CONTACT_WINDOW,
            )


def _move(tx, row, status, reason, *, ready_at=None, delivery_id=None, persona=None):
    tx.connection.execute(
        text("""
        UPDATE social_agenda SET status=:status,reason=:reason,ready_at=COALESCE(:ready,ready_at),
          delivery_id=:delivery,selected_sequence=:selected,persona_revision=:persona,
          changed_at=:now,revision=revision+1
        WHERE character_id=:character AND agenda_id=:agenda
    """),
        {
            "status": status,
            "reason": reason,
            "ready": ready_at,
            "delivery": delivery_id,
            "selected": tx.position if delivery_id else None,
            "persona": persona,
            "now": tx.now,
            "character": tx.character,
            "agenda": row["agenda_id"],
        },
    )


def _defer(tx, row, reason, until):
    if until >= row["expires_at"]:
        _move(tx, row, "expired", reason)
    else:
        _move(tx, row, "deferred", reason, ready_at=until)


def _topic(tx, row):
    params = {**_contact_params(tx, row), "permission_revision": row["permission_revision"]}
    contact_is_current = tx.connection.execute(
        text("""
        SELECT EXISTS (
          SELECT 1 FROM events e LEFT JOIN memory_sources m ON m.event_id=e.event_id
          JOIN channel_conversations c ON c.character_id=e.character_id
            AND c.channel_id=e.channel_id AND c.conversation_id=e.conversation_id
          JOIN channel_accounts a ON a.character_id=e.character_id AND a.channel_id=e.channel_id
          JOIN actor_grants g ON g.character_id=a.character_id AND g.subject_id=a.connector_subject
          WHERE e.character_id=:character AND e.channel_id=:channel AND e.conversation_id=:conversation
            AND a.allow_proactive AND g.scope_revision=:permission_revision
            AND e.event_id=:contact AND e.type='message.received'
            AND e.data->>'kind' IN ('created','edited')
            AND e.recorded_at BETWEEN :since AND :now AND m.deleted_at IS NULL
            AND m.raw_pruned_at IS NULL
        )
    """),
        params,
    ).scalar_one()
    if not contact_is_current:
        return None
    if row["kind"] == "agreement":
        scope = MemoryScope(tx.character, FIXTURE_OWNER, row["channel_id"], row["conversation_id"])
        record = (
            tx.connection.execute(
                text("""
            SELECT project_label,project_version,next_step,revision FROM memory_records
            WHERE character_id=:character AND channel_id=:channel AND conversation_id=:conversation
              AND record_id=:record AND category='project' AND plan_state='paused'
              AND resume_at<=:now AND valid_until IS NULL AND deleted_at IS NULL
        """),
                {**params, "record": row["memory_record_id"]},
            )
            .mappings()
            .one_or_none()
        )
        if record and record["revision"] == row["memory_revision"]:
            label = record["project_label"]
            return (
                f"上次说过这个时候再聊「{label}」第 {record['project_version']} 版。接下来是{record['next_step']}，你现在方便吗？",
                scope,
                (MemoryReference(row["memory_record_id"], row["memory_revision"]),),
            )
        return None
    if row["kind"] == "activity":
        kind = tx.connection.execute(
            text("""
            SELECT e.data->>'kind' FROM events e JOIN room_activities r
              ON r.character_id=e.character_id AND r.activity_id=e.data->>'activity_id'
            WHERE e.character_id=:character AND e.event_id=:event AND e.type='activity.changed'
              AND e.source='runtime' AND e.data->>'status'='completed' AND r.status='completed'
        """),
            {**params, "event": row["evidence_event_id"]},
        ).scalar_one_or_none()
        return (SHAREABLE[kind], None, ()) if kind in SHAREABLE else None
    return ("有阵子没聊啦。我这会儿有空，你最近在忙些什么？", None, ())


def delivery_agenda_valid(tx, delivery):
    if not delivery["idempotency_key"].startswith(SOCIAL_AGENDA_PREFIX):
        return True
    # 领取和开始发送都复核到期、权限和依据。退回或取消后的旧递送不能借旧租约继续。
    row = (
        tx.connection.execute(
            text("""
        SELECT a.*, EXISTS (
            SELECT 1 FROM events e WHERE e.character_id=a.character_id
              AND e.channel_id=a.channel_id AND e.conversation_id=a.conversation_id
              AND e.type='message.received' AND e.sequence>a.selected_sequence
              AND e.data->>'kind' IN ('created','edited')
        ) AS incoming_now FROM social_agenda a
        WHERE a.character_id=:character AND a.delivery_id=:delivery
    """),
            {"character": tx.character, "delivery": delivery["delivery_id"]},
        )
        .mappings()
        .one_or_none()
    )
    return bool(
        row
        and row["status"] == "queued"
        and not row["incoming_now"]
        and (
            row["persona_revision"] is None
            or row["persona_revision"] == persona_revision(tx.connection, tx.character)
        )
        and tx.now < row["expires_at"]
        and not _quiet_until(tx)
        and _topic(tx, row)
    )


def _cooldown(tx, row):
    recent = tx.connection.execute(
        text("""
        SELECT max(created_at) FILTER (WHERE idempotency_key LIKE ANY(CAST(:prefixes AS text[]))) AS role_last,
          max(created_at) FILTER (WHERE conversation_id=:conversation AND channel_id=:channel) AS chat_last,
          max(created_at) FILTER (
            WHERE conversation_id=:conversation AND channel_id=:channel
              AND idempotency_key LIKE ANY(CAST(:prefixes AS text[]))
          ) AS chat_proactive,
          count(*) FILTER (WHERE idempotency_key LIKE ANY(CAST(:prefixes AS text[]))) AS daily,
          min(created_at) FILTER (WHERE idempotency_key LIKE ANY(CAST(:prefixes AS text[]))) AS earliest
        FROM deliveries WHERE character_id=:character AND created_at>:yesterday
          AND status NOT IN ('revoked','expired')
    """),
        {
            **_contact_params(tx, row),
            "prefixes": [SOCIAL_AGENDA_PREFIX + "%", CHANNEL_EVIDENCE_PREFIX + "notice:%"],
            "yesterday": tx.now - timedelta(days=1),
        },
    ).one()
    deadlines = [tx.now]
    for last, interval in (
        (recent.role_last, ROLE_COOLDOWN),
        (recent.chat_last, DIRECT_COOLDOWN),
        (recent.chat_proactive, CONVERSATION_COOLDOWN),
    ):
        if last:
            deadlines.append(last + interval)
    if recent.daily >= MAX_PER_DAY:
        deadlines.append(recent.earliest + timedelta(days=1))
    return max(deadlines)


def _delay_reason(tx, row, affect, incoming, *, prefers_chat=False):
    if quiet := _quiet_until(tx):
        return "quiet_hours", quiet
    if tx.state["sleep_phase"] != "awake":
        return "sleeping", tx.now + REEVALUATE
    if incoming:
        return "incoming_first", tx.now + REEVALUATE
    activity = tx.state.get("activity") or {}
    if activity.get("status") == "running" and activity.get("kind") in BUSY_ACTIVITIES:
        return "busy", tx.now + REEVALUATE
    minimum = {"agreement": 0.28, "activity": 0.42, "relationship": 0.58, "connection": 0.42}[
        row["kind"]
    ]
    if affect.social_energy < minimum or affect.fatigue >= 0.78 or affect.pressure >= 0.75:
        return "low_social_energy", tx.now + REEVALUATE
    threshold = 0.48 if prefers_chat else 0.55
    if row["kind"] == "relationship" and affect.boredom < threshold:
        return "occupied", tx.now + REEVALUATE
    cooldown = _cooldown(tx, row)
    return ("cooldown", cooldown) if cooldown > tx.now else None


def _queue_connection_notice(tx, outbox, contacts, affect, incoming):
    approved = [
        item
        for item in contacts
        if item.kind == "private" and diagnostic_audience(tx, item.channel_id, item.conversation_id)
    ]
    if incoming or not approved:
        return
    evidence = connection_evidence(tx.connection, tx.character)
    healthy = {
        row["channel_id"]
        for row in evidence
        if row["code"] == "ready" and tx.now < row["checked_at"] + FRESH_FOR
    }
    target = next((item for item in approved if item.channel_id in healthy), None)
    if target is None:
        return
    route = {
        "channel_id": target.channel_id,
        "conversation_id": target.conversation_id,
        "contact_event_id": target.event_id,
        "kind": "connection",
    }
    if (
        _delay_reason(tx, route, affect, incoming)
        or not outbox.channel_state(tx, target.channel_id)[0]
    ):
        return
    for status in evidence:
        if not status["episode_id"] or status["last_reported_at"]:
            continue
        phrase, deadline = connection_summary(tx, status)
        if deadline is None:
            continue
        key = f"{CHANNEL_EVIDENCE_PREFIX}notice:{status['episode_id']}:{status['version']}"
        prior = tx.connection.execute(
            text("SELECT 1 FROM deliveries WHERE character_id=:character AND idempotency_key=:key"),
            {"character": tx.character, "key": key},
        ).scalar_one_or_none()
        if prior:
            continue
        draft = outbox.enqueue(
            tx,
            channel_id=target.channel_id,
            conversation_id=target.conversation_id,
            idempotency_key=key,
            content={"text": phrase, "media_refs": []},
            expires_at=deadline,
        )
        bind_channel_evidence(
            tx,
            draft["delivery_id"],
            ChannelEvidenceRef(status["channel_id"], status["version"], deadline),
        )
        return


def advance_social(
    tx: RuntimeTransaction,
    *,
    incoming: bool,
    prefers_chat=False,
    persona: int | None = None,
    agreements_only: bool = False,
) -> str | None:
    # 复用认知重评节律，未配置主动渠道时只做一次小查询。
    enabled = tx.connection.execute(
        text("""
        SELECT 1 FROM channel_accounts WHERE character_id=:character AND allow_proactive LIMIT 1
    """),
        {"character": tx.character},
    ).scalar_one_or_none()
    if not enabled:
        return None
    values = tx.connection.execute(
        text("""
        SELECT state FROM cognition_state WHERE character_id=:character
    """),
        {"character": tx.character},
    ).scalar_one_or_none()
    affect = Affect(**values) if values else Affect()
    contacts = _contacts(tx)
    if contacts:
        _discover(tx, contacts, affect)
    if prefers_chat and affect.boredom >= 0.48 and not incoming and not _quiet_until(tx):
        for contact in sorted(
            contacts, key=lambda value: (value.days, value.heard_at), reverse=True
        ):
            route = {"channel_id": contact.channel_id, "conversation_id": contact.conversation_id}
            if _cooldown(tx, {**route, "contact_event_id": contact.event_id}) > tx.now:
                continue
            key = f"boredom:{contact.event_id}"
            already_planned = tx.connection.execute(
                text(
                    "SELECT 1 FROM social_agenda WHERE character_id=:character AND topic_key=:key"
                ),
                {"character": tx.character, "key": key},
            ).scalar_one_or_none()
            if not already_planned:
                _add(tx, contact, "relationship", key, tx.now, tx.now + ACTIVITY_WINDOW)
                break
    tx.connection.execute(
        text("""
        UPDATE social_agenda SET status='expired',reason='topic_expired',
          changed_at=:now,revision=revision+1
        WHERE character_id=:character AND expires_at<=:now AND status IN ('waiting','deferred')
    """),
        {"character": tx.character, "now": tx.now},
    )
    rows = (
        tx.connection.execute(
            text("""
        SELECT * FROM social_agenda WHERE character_id=:character AND ready_at<=:now
          AND expires_at>:now AND status IN ('waiting','deferred')
          AND (NOT :agreements_only OR kind='agreement')
        ORDER BY CASE kind WHEN 'agreement' THEN 0 WHEN 'activity' THEN 1 ELSE 2 END,ready_at,agenda_id
        LIMIT 12
    """),
            {"character": tx.character, "now": tx.now, "agreements_only": agreements_only},
        )
        .mappings()
        .all()
    )
    outbox = Outbox(tx.connection.engine)
    for row in rows:
        if not outbox.permits_proactive(tx, row["channel_id"]) or not outbox.has_target_sender(
            tx, row["channel_id"], row["conversation_id"]
        ):
            _move(tx, row, "cancelled", "permission_changed")
            continue
        if not outbox.channel_state(tx, row["channel_id"])[0]:
            _defer(tx, row, "channel_disabled", tx.now + REEVALUATE)
            continue
        topic = _topic(tx, row)
        if topic is None:
            _move(tx, row, "cancelled", "evidence_changed")
            continue
        if delay := _delay_reason(tx, row, affect, incoming, prefers_chat=prefers_chat):
            _defer(tx, row, *delay)
            continue
        content, scope, refs = topic
        try:
            binding = (
                MemoryStore().bind(tx.connection, scope, refs, DRAFT_PURPOSE, tx.now)
                if scope
                else None
            )
            draft = outbox.enqueue(
                tx,
                channel_id=row["channel_id"],
                conversation_id=row["conversation_id"],
                idempotency_key=f"{SOCIAL_AGENDA_PREFIX}{row['agenda_id']}:{row['revision']}",
                content={"text": content, "media_refs": []},
                expires_at=min(row["expires_at"], tx.now + timedelta(minutes=2)),
                memory_binding=binding,
            )
        except ApplicationError as error:
            if error.status not in {403, 404, 409}:
                raise
            _move(tx, row, "cancelled", "evidence_changed")
            continue
        _move(tx, row, "queued", "selected", delivery_id=draft["delivery_id"], persona=persona)
        # 每次认知重评最多取一个计划，即使两个会话同时有话题。
        return draft["delivery_id"]
    if persona is None:
        _queue_connection_notice(tx, outbox, contacts, affect, incoming)
    return None


def control_agenda(tx: RuntimeTransaction, agenda_id: str, revision: int, action: str, until=None):
    row = (
        tx.connection.execute(
            text("""
        SELECT * FROM social_agenda WHERE character_id=:character AND agenda_id=:agenda
    """),
            {"character": tx.character, "agenda": agenda_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise ApplicationError(404, "social_agenda_not_found")
    if (
        row["revision"] != revision
        or row["status"] not in ("waiting", "deferred", "queued")
        or row["expires_at"] <= tx.now
    ):
        raise ApplicationError(409, "social_agenda_changed")
    if action == "defer" and (until is None or not tx.now < until < row["expires_at"]):
        raise ApplicationError(422, "invalid_social_deferral")
    if row["delivery_id"]:
        outbox = Outbox(tx.connection.engine)
        draft = outbox.get(tx, row["delivery_id"])
        if draft["status"] not in ("queued", "leased"):
            raise ApplicationError(409, "social_delivery_started")
        outbox.transition(tx, draft, status="revoked", active_lease_id=None)
    if action == "defer":
        _move(tx, row, "deferred", "owner_deferred", ready_at=until)
    else:
        _move(tx, row, "cancelled", "owner_cancelled")
    return {"revision": revision + 1}
