from sqlalchemy import text
from sqlalchemy.engine import Connection

from digital_life.adapters.storage.database import make_engine, verify_database
from digital_life.config import (
    FIXTURE_CHANNEL,
    FIXTURE_CHARACTER,
    FIXTURE_GROUP,
    FIXTURE_PRIVATE,
    SYNTHETIC_ANCHOR,
    database_url,
    require_fixture_profile,
)


def seed_fixture(connection: Connection) -> None:
    connection.execute(
        text("""
        INSERT INTO characters (
            character_id, state_revision, mode, runtime_status, world_anchor,
            world_timezone, sleep_since, last_state_at
        )
        VALUES (:character, 1, 'on_demand', 'offline', :anchor, 'Asia/Shanghai', :anchor, :anchor)
        ON CONFLICT (character_id) DO NOTHING
        """),
        {"character": FIXTURE_CHARACTER, "anchor": SYNTHETIC_ANCHOR},
    )
    connection.execute(
        text("""
        INSERT INTO character_streams (character_id)
        VALUES (:character) ON CONFLICT (character_id) DO NOTHING
        """),
        {"character": FIXTURE_CHARACTER},
    )
    grants = (
        ("fixture-owner", ["character.read", "character.control", "character.admin"], True, []),
        ("fixture-reader", ["character.read"], False, [FIXTURE_GROUP]),
        ("fixture-channel", ["channel.inbound"], False, [FIXTURE_GROUP, FIXTURE_PRIVATE]),
    )
    connection.execute(
        text("""
        INSERT INTO actor_grants (
            character_id, subject_id, capabilities, read_all, channel_id, conversation_ids
        ) VALUES (:character, :subject, :capabilities, :read_all, :channel, :conversations)
        ON CONFLICT (character_id, subject_id) DO NOTHING
        """),
        [
            {
                "character": FIXTURE_CHARACTER,
                "subject": subject,
                "capabilities": capabilities,
                "read_all": read_all,
                "channel": FIXTURE_CHANNEL if conversations else None,
                "conversations": conversations,
            }
            for subject, capabilities, read_all, conversations in grants
        ],
    )


def main() -> None:
    require_fixture_profile()
    engine = make_engine(database_url())
    try:
        verify_database(engine)
        with engine.begin() as connection:
            seed_fixture(connection)
    finally:
        engine.dispose()
