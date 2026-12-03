from datetime import timedelta
from hashlib import sha256
from zoneinfo import ZoneInfo

from sqlalchemy import text

from digital_life.adapters.models.mock import BudgetedMockModel
from digital_life.adapters.storage.outbox import Outbox
from digital_life.cognition.policy import SocialTarget
from digital_life.cognition.runtime import advance_cognition
from digital_life.config import FIXTURE_DESKTOP, FIXTURE_DESKTOP_PRIVATE
from digital_life.errors import ApplicationError
from digital_life.runtime.store import RuntimeTransaction
from digital_life.world.room import advance_room


def fixture_targets(tx: RuntimeTransaction) -> tuple[SocialTarget, ...]:
    quiet = not 7 <= tx.now.astimezone(ZoneInfo(tx.state["world_timezone"])).hour < 23
    rows = tx.connection.execute(
        text("""
        SELECT e.channel_id, e.conversation_id, MAX(e.recorded_at) AS heard_at,
               (SELECT MAX(d.created_at) FROM deliveries d WHERE d.character_id = e.character_id
                AND d.channel_id = e.channel_id AND d.conversation_id = e.conversation_id) AS last_sent,
               (SELECT COUNT(*) FROM deliveries d WHERE d.character_id = e.character_id
                AND d.channel_id = e.channel_id AND d.conversation_id = e.conversation_id
                AND d.created_at >= :last_day) AS daily_attempts
        FROM events e
        WHERE e.character_id = :character AND e.type = 'message.received'
          AND (
            (e.channel_id IN ('sim-chat-account','sim-telegram-account')
              AND e.conversation_id IN ('sim-private','sim-group','sim-telegram-private','sim-telegram-group'))
            OR (e.channel_id = :desktop AND e.conversation_id = :desktop_conversation)
          )
          AND e.recorded_at BETWEEN :recent AND :now
          AND EXISTS (
              SELECT 1 FROM actor_grants g WHERE g.character_id = e.character_id
                AND g.channel_id = e.channel_id AND e.conversation_id = ANY(g.conversation_ids)
                AND 'channel.outbound' = ANY(g.capabilities)
          )
        GROUP BY e.character_id, e.channel_id, e.conversation_id
        """),
        {
            "character": tx.character,
            "now": tx.now,
            "recent": tx.now - timedelta(hours=3),
            "last_day": tx.now - timedelta(days=1),
            "desktop": FIXTURE_DESKTOP,
            "desktop_conversation": FIXTURE_DESKTOP_PRIVATE,
        },
    ).mappings()
    return tuple(
        SocialTarget(
            row["channel_id"],
            row["conversation_id"],
            allowed=True,
            quiet_hours=quiet,
            last_sent_at=row["last_sent"],
            topic_valid_until=row["heard_at"] + timedelta(hours=3),
            recent_sends=row["daily_attempts"],
            incoming=tx.now - row["heard_at"] < timedelta(minutes=3),
            has_conversation_evidence=True,
        )
        for row in rows
    )


def advance_life(tx: RuntimeTransaction, *, simulated_social: bool = False) -> None:
    advance_room(tx)
    targets = fixture_targets(tx) if simulated_social and tx.state["sleep_phase"] == "awake" else ()
    decision = advance_cognition(
        tx,
        model=BudgetedMockModel(tx.connection, tx.character, tx.state["mode"], tx.now),
        targets=targets,
    )
    if (
        decision is None
        or decision.action.target is None
        or decision.action.kind != "chat_candidate"
    ):
        return
    target = decision.action.target
    window = int(tx.now.timestamp()) // 1200
    key = sha256(f"{target.channel_id}/{target.conversation_id}/{window}".encode()).hexdigest()
    text_value = (
        "我看到了。手头这件做完，我再回来聊。"
        if target.incoming
        else ("我刚停下来休息一会儿。你最近在忙什么？")
    )
    try:
        Outbox(tx.connection.engine).enqueue(
            tx,
            channel_id=target.channel_id,
            conversation_id=target.conversation_id,
            idempotency_key=f"fixture-social:{key}",
            content={"text": text_value, "media_refs": []},
            expires_at=tx.now + timedelta(minutes=2),
        )
    except ApplicationError as error:
        if error.status not in {403, 404, 409}:
            raise
