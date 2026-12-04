import argparse
import os

from sqlalchemy import text
from sqlalchemy.engine import Connection

from digital_life.adapters.storage.database import make_engine, verify_database
from digital_life.config import (
    FIXTURE_CHANNEL,
    FIXTURE_CHARACTER,
    FIXTURE_DESKTOP,
    FIXTURE_DESKTOP_PRIVATE,
    FIXTURE_DISCORD,
    FIXTURE_GROUP,
    FIXTURE_OWNER,
    FIXTURE_PRIVATE,
    FIXTURE_TELEGRAM,
    FIXTURE_TELEGRAM_GROUP,
    FIXTURE_TELEGRAM_PRIVATE,
    SYNTHETIC_ANCHOR,
    database_url,
    require_fixture_profile,
)
from digital_life.plugins.presentation import (
    DESKTOP_PET,
    LIFE_PERMISSION,
    PRESENTATION_PLUGINS,
    SCENES,
)


def seed_fixture(
    connection: Connection,
    *,
    integrations: bool = False,
    desktop_chat: bool = False,
    presentation_subjects: tuple[str, ...] = (),
    default_desktop_pet: bool = False,
) -> None:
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
    if default_desktop_pet:
        # 合包首次运行启用桌宠。用户关掉或卸载后，重复初始化不覆盖该选择。
        connection.execute(
            text("""
            WITH preset AS (
                INSERT INTO presentation_plugins (character_id, plugin_id, enabled)
                SELECT :character, :plugin, true
                WHERE NOT EXISTS (SELECT 1 FROM presentation_plugins WHERE character_id=:character AND plugin_id=:scene)
                  AND NOT EXISTS (SELECT 1 FROM scene_preferences WHERE character_id=:character)
                ON CONFLICT DO NOTHING RETURNING character_id
            )
            INSERT INTO presentation_plugins(character_id, plugin_id, enabled)
            SELECT character_id, :scene, false FROM preset ON CONFLICT DO NOTHING
            """),
            {"character": FIXTURE_CHARACTER, "plugin": DESKTOP_PET, "scene": SCENES},
        )
    connection.execute(
        text("""
        INSERT INTO character_streams (character_id)
        VALUES (:character) ON CONFLICT (character_id) DO NOTHING
        """),
        {"character": FIXTURE_CHARACTER},
    )
    channel_capabilities = ["channel.inbound"] + (["channel.outbound"] if integrations else [])
    grants = [
        (
            FIXTURE_OWNER,
            ["character.read", "character.control", "character.admin"],
            True,
            None,
            [],
        ),
        ("fixture-reader", ["character.read"], False, FIXTURE_CHANNEL, [FIXTURE_GROUP]),
        (
            "fixture-channel",
            channel_capabilities,
            False,
            FIXTURE_CHANNEL,
            [FIXTURE_GROUP, FIXTURE_PRIVATE],
        ),
    ]
    grants.extend(
        (subject, [LIFE_PERMISSION], False, None, []) for subject in presentation_subjects
    )
    if integrations:
        grants.extend(
            [
                (
                    "fixture-telegram",
                    channel_capabilities,
                    False,
                    FIXTURE_TELEGRAM,
                    [FIXTURE_TELEGRAM_GROUP, FIXTURE_TELEGRAM_PRIVATE],
                ),
                ("fixture-sensor", ["sensor.write"], False, None, []),
                ("discord-connector", channel_capabilities, False, FIXTURE_DISCORD, []),
            ]
        )
        if desktop_chat:
            grants.append(
                (
                    "fixture-desktop",
                    channel_capabilities,
                    False,
                    FIXTURE_DESKTOP,
                    [FIXTURE_DESKTOP_PRIVATE],
                )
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
                "channel": channel,
                "conversations": conversations,
            }
            for subject, capabilities, read_all, channel, conversations in grants
        ],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the local synthetic character.")
    parser.add_argument(
        "--desktop-defaults", action="store_true", help="Enable the built-in pet on first setup."
    )
    parser.add_argument(
        "--upgrade-fixture-channel",
        action="store_true",
        help="Explicitly grant W5 delivery access to an existing W1 synthetic channel.",
    )
    args = parser.parse_args()
    require_fixture_profile()
    engine = make_engine(database_url())
    try:
        verify_database(engine)
        with engine.begin() as connection:
            seed_fixture(
                connection,
                integrations=os.getenv("DL_INTEGRATIONS_ENABLED", "1") == "1",
                desktop_chat=bool(os.getenv("DL_FIXTURE_DESKTOP_TOKEN")),
                default_desktop_pet=args.desktop_defaults
                and bool(os.getenv("DL_DESKTOP_PET_TOKEN")),
                presentation_subjects=tuple(
                    plugin.subject
                    for plugin in PRESENTATION_PLUGINS
                    if os.getenv(plugin.token_variable)
                ),
            )
            if args.upgrade_fixture_channel:
                connection.execute(
                    text("""
                    UPDATE actor_grants SET capabilities = array_append(capabilities,'channel.outbound'),
                        scope_revision = scope_revision + 1
                    WHERE character_id = :character AND subject_id = 'fixture-channel'
                      AND channel_id = :channel AND capabilities = ARRAY['channel.inbound']
                """),
                    {"character": FIXTURE_CHARACTER, "channel": FIXTURE_CHANNEL},
                )
    finally:
        engine.dispose()
