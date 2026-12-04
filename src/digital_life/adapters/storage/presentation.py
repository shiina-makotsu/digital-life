from datetime import datetime

from sqlalchemy import text
from sqlalchemy.engine import Connection

from digital_life.adapters.storage.repository import Repository, utc_text
from digital_life.errors import ApplicationError
from digital_life.plugins.presentation import DESKTOP_PET, SCENES, PresentationPlugin

DESKTOP_SWITCH = "builtin.desktop-host"
EXCLUSIVE = {DESKTOP_PET: SCENES, SCENES: DESKTOP_PET}


def read_setting(
    connection: Connection, character: str, plugin_id: str, *, default_enabled: bool = False
) -> dict:
    row = (
        connection.execute(
            text("""
            SELECT installed, enabled, connection_revision, changed_at FROM presentation_plugins
            WHERE character_id = :character AND plugin_id = :plugin
            """),
            {"character": character, "plugin": plugin_id},
        )
        .mappings()
        .one_or_none()
    )
    return {
        "installed": row["installed"] if row else True,
        "enabled": row["enabled"] if row else default_enabled,
        "connection_revision": row["connection_revision"] if row else 1,
        "changed_at": utc_text(row["changed_at"]) if row and row["changed_at"] else None,
    }


def connection_view(connection: Connection, character: str, plugin: PresentationPlugin) -> dict:
    return {"manifest": plugin.manifest(), **read_setting(connection, character, plugin.plugin_id)}


def environment_mode(connection: Connection, character: str) -> str:
    if read_setting(connection, character, DESKTOP_PET)["enabled"]:
        return (
            "desktop"
            if read_setting(connection, character, DESKTOP_SWITCH, default_enabled=True)["enabled"]
            else "none"
        )
    return (
        "scenes"
        if read_setting(connection, character, SCENES, default_enabled=True)["enabled"]
        else "none"
    )


def set_setting(
    connection: Connection,
    character: str,
    plugin_id: str,
    *,
    enabled: bool,
    if_revision: int,
    now: datetime,
    installed: bool | None = None,
    default_enabled: bool = False,
) -> dict:
    if plugin_id in EXCLUSIVE or plugin_id == DESKTOP_SWITCH:
        # 工作进程和两边的开关共用角色事务，另一种空间不会在切换过程中被选用。
        Repository.lock_stream(connection, character)
    if enabled and plugin_id in EXCLUSIVE:
        other = EXCLUSIVE[plugin_id]
        applies_by_default = other == SCENES
        current = read_setting(connection, character, other, default_enabled=applies_by_default)
        _set_setting(
            connection,
            character,
            other,
            enabled=False,
            if_revision=current["connection_revision"],
            now=now,
            installed=None,
            default_enabled=applies_by_default,
        )
    return _set_setting(
        connection,
        character,
        plugin_id,
        enabled=enabled,
        if_revision=if_revision,
        now=now,
        installed=installed,
        default_enabled=default_enabled,
    )


def _set_setting(
    connection: Connection,
    character: str,
    plugin_id: str,
    *,
    enabled: bool,
    if_revision: int,
    now: datetime,
    installed: bool | None,
    default_enabled: bool,
) -> dict:
    key = {"character": character, "plugin": plugin_id}
    if enabled and installed is False:
        raise ApplicationError(409, "plugin_not_installed")
    initial_installed = installed is not False
    changed = enabled != default_enabled or not initial_installed
    inserted = connection.execute(
        text("""
        INSERT INTO presentation_plugins(character_id, plugin_id, enabled, installed, connection_revision, changed_at)
        VALUES (:character, :plugin, :enabled, :installed, :revision, :now)
        ON CONFLICT (character_id, plugin_id) DO NOTHING
        """),
        {
            **key,
            "enabled": enabled,
            "installed": initial_installed,
            "revision": 2 if changed else 1,
            "now": now if changed else None,
        },
    )
    if inserted.rowcount == 1:
        if if_revision != 1:
            raise ApplicationError(409, "plugin_connection_changed")
        return read_setting(connection, character, plugin_id)
    current = (
        connection.execute(
            text("""
            SELECT installed, enabled, connection_revision FROM presentation_plugins
            WHERE character_id = :character AND plugin_id = :plugin FOR UPDATE
            """),
            key,
        )
        .mappings()
        .one()
    )
    if if_revision != current["connection_revision"]:
        raise ApplicationError(409, "plugin_connection_changed")
    # 旧客户端只发送开关值。省略安装状态时沿用当前值，避免误装已卸载的插件。
    if installed is None:
        installed = current["installed"]
    if enabled and not installed:
        raise ApplicationError(409, "plugin_not_installed")
    if enabled != current["enabled"] or installed != current["installed"]:
        connection.execute(
            text("""
            UPDATE presentation_plugins SET installed = :installed, enabled = :enabled, changed_at = :now,
                connection_revision = connection_revision + 1
            WHERE character_id = :character AND plugin_id = :plugin
            """),
            {**key, "installed": installed, "enabled": enabled, "now": now},
        )
    return read_setting(connection, character, plugin_id, default_enabled=default_enabled)


def set_connection(
    connection: Connection,
    character: str,
    plugin: PresentationPlugin,
    *,
    enabled: bool,
    if_revision: int,
    now: datetime,
    installed: bool | None = None,
) -> dict:
    setting = set_setting(
        connection,
        character,
        plugin.plugin_id,
        enabled=enabled,
        if_revision=if_revision,
        now=now,
        installed=installed,
    )
    return {"manifest": plugin.manifest(), **setting}
