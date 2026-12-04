from datetime import datetime

from sqlalchemy import text
from sqlalchemy.engine import Connection

from digital_life.adapters.storage.repository import utc_text
from digital_life.errors import ApplicationError
from digital_life.plugins.presentation import PresentationPlugin


def connection_view(connection: Connection, character: str, plugin: PresentationPlugin) -> dict:
    row = (
        connection.execute(
            text("""
            SELECT enabled, connection_revision, changed_at FROM presentation_plugins
            WHERE character_id = :character AND plugin_id = :plugin
            """),
            {"character": character, "plugin": plugin.plugin_id},
        )
        .mappings()
        .one_or_none()
    )
    return {
        "manifest": plugin.manifest(),
        "enabled": row["enabled"] if row else False,
        "connection_revision": row["connection_revision"] if row else 1,
        "changed_at": utc_text(row["changed_at"]) if row and row["changed_at"] else None,
    }


def set_connection(
    connection: Connection,
    character: str,
    plugin: PresentationPlugin,
    *,
    enabled: bool,
    if_revision: int,
    now: datetime,
) -> dict:
    key = {"character": character, "plugin": plugin.plugin_id}
    connection.execute(
        text("""
        INSERT INTO presentation_plugins (character_id, plugin_id)
        VALUES (:character, :plugin) ON CONFLICT DO NOTHING
        """),
        key,
    )
    current = (
        connection.execute(
            text("""
            SELECT enabled, connection_revision FROM presentation_plugins
            WHERE character_id = :character AND plugin_id = :plugin FOR UPDATE
            """),
            key,
        )
        .mappings()
        .one()
    )
    if if_revision != current["connection_revision"]:
        raise ApplicationError(409, "plugin_connection_changed")
    if enabled != current["enabled"]:
        connection.execute(
            text("""
            UPDATE presentation_plugins SET enabled = :enabled, changed_at = :now,
                connection_revision = connection_revision + 1
            WHERE character_id = :character AND plugin_id = :plugin
            """),
            {**key, "enabled": enabled, "now": now},
        )
    return connection_view(connection, character, plugin)
