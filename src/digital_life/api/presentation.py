from collections.abc import Callable
from datetime import datetime

from fastapi import Body, Depends, FastAPI, Query

from digital_life.adapters.storage.presentation import (
    DESKTOP_SWITCH,
    connection_view,
    read_setting,
    set_connection,
    set_setting,
)
from digital_life.adapters.storage.repository import Repository
from digital_life.contracts import accepts_schema
from digital_life.cursors import CursorCodec, CursorScope
from digital_life.errors import ApplicationError
from digital_life.plugins.presentation import LIFE_PERMISSION, PRESENTATION_PLUGINS
from digital_life.plugins.scenes import active_scene
from digital_life.world.projection import read_life_page

CHARACTER_ROOT = "/v1/characters/{character_id}"
PRESENTATION_SUBJECTS = {plugin.subject: plugin for plugin in PRESENTATION_PLUGINS}


def presentation_grant(connection, repository, character_id: str, subject: str) -> CursorScope:
    grant = repository.get_grant(connection, character_id, subject, LIFE_PERMISSION)
    plugin = PRESENTATION_SUBJECTS.get(subject)
    if plugin is None:
        raise ApplicationError(403, "plugin_scope_denied")
    # 生活投影和图片请求使用相同的启停与角色授权。
    binding = read_setting(connection, character_id, plugin.plugin_id)
    desktop = read_setting(connection, character_id, DESKTOP_SWITCH, default_enabled=True)
    if not desktop["enabled"] or not binding["enabled"]:
        raise ApplicationError(403, "plugin_disabled")
    return CursorScope(
        subject,
        character_id,
        grant["scope_revision"],
        f"life:{plugin.plugin_id}:{binding['connection_revision']}:{desktop['connection_revision']}",
    )


def mount_presentation_routes(
    app: FastAPI,
    repository: Repository,
    codec: CursorCodec,
    authenticate: Callable,
    clock: Callable[[], datetime],
) -> None:
    authenticated = Depends(authenticate)
    plugins = {plugin.plugin_id: plugin for plugin in PRESENTATION_PLUGINS}

    def desktop_switch(connection, character_id: str) -> dict:
        view = read_setting(connection, character_id, DESKTOP_SWITCH, default_enabled=True)
        del view["installed"]
        return view

    @app.get(CHARACTER_ROOT + "/desktop-plugin", operation_id="getDesktopPlugin")
    def get_desktop_plugin(character_id: str, subject: str = authenticated) -> dict:
        with repository.read() as connection:
            repository.get_grant(connection, character_id, subject, "character.admin")
            return desktop_switch(connection, character_id)

    @app.put(CHARACTER_ROOT + "/desktop-plugin", operation_id="setDesktopPlugin")
    def set_desktop_plugin(
        character_id: str, body: object = Body(), subject: str = authenticated
    ) -> dict:
        with repository.engine.begin() as connection:
            repository.get_grant(connection, character_id, subject, "character.admin")
            if not accepts_schema("DesktopPluginSetting", body):
                raise ApplicationError(422, "invalid_request")
            view = set_setting(
                connection, character_id, DESKTOP_SWITCH, **body, now=clock(), default_enabled=True
            )
            del view["installed"]
            return view

    @app.get(CHARACTER_ROOT + "/presentation-plugins", operation_id="listPresentationPlugins")
    def list_presentation_plugins(character_id: str, subject: str = authenticated) -> dict:
        with repository.read() as connection:
            repository.get_grant(connection, character_id, subject, "character.admin")
            return {
                "desktop": desktop_switch(connection, character_id),
                "plugins": [
                    connection_view(connection, character_id, plugin)
                    for plugin in PRESENTATION_PLUGINS
                ],
            }

    @app.put(
        CHARACTER_ROOT + "/presentation-plugins/{plugin_id}", operation_id="setPresentationPlugin"
    )
    def set_presentation_plugin(
        character_id: str, plugin_id: str, body: object = Body(), subject: str = authenticated
    ) -> dict:
        with repository.engine.begin() as connection:
            repository.get_grant(connection, character_id, subject, "character.admin")
            plugin = plugins.get(plugin_id)
            if plugin is None:
                raise ApplicationError(404, "plugin_not_found")
            if not accepts_schema("PresentationPluginSetting", body):
                raise ApplicationError(422, "invalid_request")
            return set_connection(
                connection,
                character_id,
                plugin,
                enabled=body["enabled"],
                if_revision=body["if_revision"],
                installed=body.get("installed"),
                now=clock(),
            )

    @app.get(CHARACTER_ROOT + "/life", operation_id="readLifeProjection")
    def read_life_projection(
        character_id: str,
        after: str | None = Query(default=None, min_length=1, max_length=2048),
        limit: int = Query(default=24, ge=1, le=100),
        subject: str = authenticated,
    ) -> dict:
        with repository.read() as connection:
            scope = presentation_grant(connection, repository, character_id, subject)
            life = read_life_page(
                connection,
                character_id,
                repository.get_state(connection, character_id),
                scope=scope,
                codec=codec,
                now=clock(),
                cursor=after,
                limit=limit,
            )
            return {**life, "scene": active_scene(connection, character_id, life)}
