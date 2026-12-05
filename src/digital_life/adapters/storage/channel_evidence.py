"""已验证的连接状态。一次探测、一次重连和连接可用是三种证据。"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text

from digital_life.adapters.storage.repository import utc_text
from digital_life.config import FIXTURE_DESKTOP, FIXTURE_DESKTOP_PRIVATE

FRESH_FOR = timedelta(minutes=2)
CHANNEL_EVIDENCE_PREFIX = "channel-evidence:"
NAMES = {"onebot": "QQ", "telegram": "Telegram", "discord": "Discord"}
REQUEST = re.compile(r"连不上|连接|断[开线了]|恢复|故障|在线|离线|可用|状态|掉线|又断|好了吗")
ALIASES = {"onebot": ("qq", "onebot"), "telegram": ("telegram", "电报"), "discord": ("discord",)}
OBSERVATION_CODES = {
    "ready",
    "operation_unconfirmed",
    "onebot_waiting_api_socket",
    "onebot_waiting_event_socket",
    "onebot_connection_changed",
    "onebot_account_mismatch",
    "telegram_token_rejected",
    "telegram_account_unverified",
    "telegram_webhook_info_unavailable",
    "telegram_webhook_already_registered",
    "telegram_webhook_not_registered",
    "telegram_webhook_mismatch",
}


@dataclass(frozen=True)
class ChannelEvidenceRef:
    channel_id: str
    version: int
    fresh_until: datetime | None


def record_observation(connection, params: dict, operation) -> None:
    values = {
        **params,
        "id": operation.operation_id,
        "kind": operation.kind,
        "code": operation.code,
        "at": operation.observed_at,
    }
    added = connection.execute(
        text("""
        INSERT INTO channel_observations
            (character_id, channel_id, operation_id, kind, code, observed_at)
        VALUES (:character, :channel, :id, :kind, :code, :at)
        ON CONFLICT DO NOTHING RETURNING operation_id
        """),
        values,
    ).scalar_one_or_none()
    if added is None:
        return
    if operation.kind == "reconnect":
        # 反向 WebSocket 握手是尝试。只能由后续校验关闭故障段。
        connection.execute(
            text("""
            UPDATE channel_connection_states
            SET version=version+1, reconnect_id=:id, reconnected_at=:at
            WHERE character_id=:character AND channel_id=:channel AND episode_id IS NOT NULL
              AND checked_at<=:at AND (reconnected_at IS NULL OR reconnected_at<=:at)
            """),
            values,
        )
        return
    connection.execute(
        text("""
        INSERT INTO channel_connection_states AS s
            (character_id, channel_id, version, code, episode_id, since, last_ready_at, check_id, checked_at)
        VALUES (:character, :channel, 1, :code,
            CASE WHEN :code='ready' THEN NULL ELSE :id END, :at,
            CASE WHEN :code='ready' THEN CAST(:at AS timestamptz) END, :id, :at)
        ON CONFLICT (character_id, channel_id) DO UPDATE SET
            version=s.version+CASE
                WHEN s.code<>EXCLUDED.code OR s.reconnected_at>s.checked_at THEN 1 ELSE 0 END,
            episode_id=CASE WHEN EXCLUDED.code='ready' THEN NULL ELSE COALESCE(s.episode_id, :id) END,
            since=CASE WHEN (s.episode_id IS NULL)<>(EXCLUDED.episode_id IS NULL)
                THEN EXCLUDED.checked_at ELSE s.since END,
            last_ready_at=COALESCE(EXCLUDED.last_ready_at, s.last_ready_at),
            reconnect_id=CASE WHEN EXCLUDED.code='ready' THEN NULL ELSE s.reconnect_id END,
            reconnected_at=CASE WHEN EXCLUDED.code='ready' THEN NULL ELSE s.reconnected_at END,
            code=EXCLUDED.code, check_id=EXCLUDED.check_id, checked_at=EXCLUDED.checked_at
        WHERE s.checked_at<=EXCLUDED.checked_at
          AND (s.reconnected_at IS NULL OR s.reconnected_at<=EXCLUDED.checked_at)
        """),
        values,
    )


def diagnostic_audience(tx, channel: str, conversation: str) -> bool:
    if (channel, conversation) == (FIXTURE_DESKTOP, FIXTURE_DESKTOP_PRIVATE):
        return True  # 本机对话走所有者会话。渠道私聊必须由所有者显式开启。
    return bool(
        tx.connection.execute(
            text("""
            SELECT 1 FROM channel_conversations c JOIN channel_accounts a USING (character_id, channel_id)
            WHERE c.character_id=:character AND c.channel_id=:channel AND c.conversation_id=:conversation
              AND c.kind='private' AND c.selected AND a.access_mode='selected' AND a.allow_diagnostics
            """),
            {"character": tx.character, "channel": channel, "conversation": conversation},
        ).scalar_one_or_none()
    )


def connection_evidence(connection, character: str) -> list[dict]:
    return [
        dict(row)
        for row in connection.execute(
            text("""
            SELECT s.*, a.platform,
              (SELECT MAX(d.reported_at) FROM channel_evidence_deliveries d
               WHERE d.character_id=s.character_id AND d.evidence_channel_id=s.channel_id
                 AND d.evidence_version=s.version) AS last_reported_at
            FROM channel_connection_states s JOIN channel_accounts a USING (character_id, channel_id)
            WHERE s.character_id=:character
              AND NOT EXISTS (
                SELECT 1 FROM console_channel_accounts c
                WHERE c.character_id=a.character_id AND c.platform=a.platform
                  AND c.account_id=a.account_id AND NOT c.enabled
              )
            ORDER BY a.platform, s.channel_id
            """),
            {"character": character},
        ).mappings()
    ]


def answer_connection_question(tx, channel: str, conversation: str, message: str):
    if not REQUEST.search(message):
        return None, None
    lowered = message.casefold()
    platforms = [
        platform for platform, names in ALIASES.items() if any(n in lowered for n in names)
    ]
    if len(platforms) != 1:
        return None, None
    name = NAMES[platforms[0]]
    if not diagnostic_audience(tx, channel, conversation):
        return "这个会话没有连接诊断权限。", None
    rows = [
        row
        for row in connection_evidence(tx.connection, tx.character)
        if row["platform"] == platforms[0]
    ]
    current_channel = next((row for row in rows if row["channel_id"] == channel), None)
    if current_channel is None and len(rows) > 1:
        return f"{name} 有多条连接。请在控制台按账号查看。", None
    status = current_channel or (rows[0] if rows else None)
    if status is None:
        return f"我还没有 {name} 的已确认连接记录。", None
    reply, fresh_until = connection_summary(tx, status)
    return reply, ChannelEvidenceRef(status["channel_id"], status["version"], fresh_until)


def connection_summary(tx, status: dict) -> tuple[str, datetime | None]:
    timezone = ZoneInfo(tx.state["world_timezone"])
    checked = status["checked_at"].astimezone(timezone).strftime("%m-%d %H:%M %Z")
    fact = f"最近检查 {checked}（{status['check_id'][:8]}）。"
    name = NAMES[status["platform"]]
    fresh_until = status["checked_at"] + FRESH_FOR
    if tx.now >= fresh_until:
        previous = "通过" if status["code"] == "ready" else "未通过"
        return f"{name} 当前待确认。上次检查{previous}。{fact}", None
    if status["code"] == "ready":
        return f"{name} 最近一次检查通过。{fact}", fresh_until
    if attempt := status["reconnect_id"]:
        when = status["reconnected_at"].astimezone(timezone).strftime("%m-%d %H:%M %Z")
        result = (
            "重连后检查仍未通过"
            if status["reconnected_at"] <= status["checked_at"]
            else "重连后尚待复核"
        )
        return (
            f"{name} 仍未确认恢复。重连握手 {when}（{attempt[:8]}），{result}。{fact}",
            fresh_until,
        )
    if status["last_ready_at"] is not None:
        previous = status["last_ready_at"].astimezone(timezone).strftime("%m-%d %H:%M %Z")
        lead = f"{name} 曾于 {previous} 确认可用，目前连续检查未通过。"
    else:
        lead = f"{name} 仍未通过连接检查。"
    return f"{lead}本故障段未见恢复尝试。{fact}", fresh_until


def evidence_view(connection, row: dict, now) -> dict:
    times = ("since", "last_ready_at", "checked_at", "reconnected_at", "last_reported_at")
    operations = connection.execute(
        text("""
        SELECT operation_id, kind, code, observed_at FROM channel_observations
        WHERE character_id=:character AND channel_id=:channel
        ORDER BY observed_at DESC, operation_id DESC LIMIT 6
        """),
        {"character": row["character_id"], "channel": row["channel_id"]},
    ).mappings()
    return {
        **row,
        **{field: utc_text(row[field]) if row[field] else None for field in times},
        "stale": row["checked_at"] + FRESH_FOR <= now,
        "recent_operations": [
            {
                **operation,
                "observed_at": utc_text(operation["observed_at"]),
                "source": "platform_gateway"
                if operation["kind"] == "reconnect"
                else "bound_connector",
            }
            for operation in operations
        ],
    }


def bind_channel_evidence(tx, delivery_id: str, evidence: ChannelEvidenceRef) -> None:
    tx.connection.execute(
        text("""
        INSERT INTO channel_evidence_deliveries
            (character_id, delivery_id, evidence_channel_id, evidence_version, fresh_until, bound_sequence)
        VALUES (:character, :delivery, :channel, :version, :deadline, :sequence)
        ON CONFLICT DO NOTHING
        """),
        {
            "character": tx.character,
            "delivery": delivery_id,
            "channel": evidence.channel_id,
            "version": evidence.version,
            "deadline": evidence.fresh_until,
            "sequence": tx.position,
        },
    )


def channel_evidence_is_current(tx, delivery) -> bool:
    if not diagnostic_audience(tx, delivery["channel_id"], delivery["conversation_id"]):
        return False
    proof = (
        tx.connection.execute(
            text("""
        SELECT evidence_channel_id, evidence_version, fresh_until, bound_sequence
        FROM channel_evidence_deliveries
        WHERE character_id=:character AND delivery_id=:delivery
        """),
            {"character": tx.character, "delivery": delivery["delivery_id"]},
        )
        .mappings()
        .one_or_none()
    )
    if proof is None or (proof["fresh_until"] is not None and proof["fresh_until"] <= tx.now):
        return False
    if delivery["reply_to_platform_message_id"] is None:
        from digital_life.cognition.social import _quiet_until

        if (
            _quiet_until(tx)
            or tx.connection.execute(
                text("""
            SELECT 1 FROM events WHERE character_id=:character AND channel_id=:channel
              AND conversation_id=:conversation AND sequence>:after
              AND type='message.received' AND data->>'kind' IN ('created', 'edited') LIMIT 1
            """),
                {
                    "character": tx.character,
                    "channel": delivery["channel_id"],
                    "conversation": delivery["conversation_id"],
                    "after": proof["bound_sequence"],
                },
            ).scalar_one_or_none()
        ):
            return False
    return any(
        row["channel_id"] == proof["evidence_channel_id"]
        and row["version"] == proof["evidence_version"]
        and (proof["fresh_until"] is not None) == (row["checked_at"] + FRESH_FOR > tx.now)
        for row in connection_evidence(tx.connection, tx.character)
    )


def mark_reported(tx, delivery_id: str, now: datetime) -> None:
    tx.connection.execute(
        text("""
        UPDATE channel_evidence_deliveries SET reported_at=COALESCE(reported_at, :now)
        WHERE character_id=:character AND delivery_id=:delivery
        """),
        {"character": tx.character, "delivery": delivery_id, "now": now},
    )
