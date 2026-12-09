"""Browser shell and owner-only views over the committed character state."""

import re
from datetime import datetime
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import Field, StringConstraints
from sqlalchemy import text

from digital_life.adapters.models.chatgpt_portable import ChatGPTStores
from digital_life.adapters.storage.personas import read_persona
from digital_life.adapters.storage.presentation import read_setting, set_setting
from digital_life.adapters.storage.repository import utc_text
from digital_life.api.channel_accounts import mount_channel_accounts
from digital_life.api.chatgpt_plan import mount_chatgpt_plan
from digital_life.api.console_auth import ConsoleSessions, LocalTicket, LoginForm
from digital_life.api.model_settings import Form
from digital_life.api.portable_storage import mount_portable_storage
from digital_life.api.project_documents import mount_project_documents
from digital_life.api.room_activities import mount_room_activities
from digital_life.api.room_weather import mount_room_weather
from digital_life.api.server_management import mount_server_management
from digital_life.cognition.persona_fields import DEFAULT_FIELDS
from digital_life.cursors import CursorScope
from digital_life.errors import ApplicationError
from digital_life.plugins.console import (
    CONSOLE_PLUGINS,
    SERVER,
    SKILLS,
    WORKSPACE,
    enabled,
    require_enabled,
)
from digital_life.plugins.scenes import scene_view
from digital_life.runtime.store import read_alarm
from digital_life.world.policy import next_morning, sleep_period
from digital_life.world.projection import read_life_page

ASSETS = files(__package__).joinpath("monitor_assets")
SCENE = files("digital_life").joinpath("web_scene")
SCENE_SOURCE = Path(__file__).resolve().parents[3] / "clients" / "desktop" / "room"
WEB_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
    "img-src 'self' data:; connect-src 'self'; frame-src 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}
PAGES = {
    "overview": "生活总览",
    "persona": "人设管理",
    "plugins": "插件",
    "skills": "Skill",
    "server": "服务器管理",
    "scenes": "场景",
    "projects": "项目",
}
SCENE_FILES = {
    "index.html": "text/html",
    "activity-labels.js": "application/javascript",
    "room.css": "text/css",
    "room.js": "application/javascript",
    "scenes.js": "application/javascript",
    "room-motion.js": "application/javascript",
    "room-objects.js": "application/javascript",
    "room-arm.js": "application/javascript",
    "room-rig-parts.js": "application/javascript",
    "room-nightwear-art.js": "application/javascript",
    "room-wardrobe-art.js": "application/javascript",
    "room-sleepwear.js": "application/javascript",
    "room-wardrobe.js": "application/javascript",
    "room-actor.js": "application/javascript",
    "room-set.js": "application/javascript",
    "desktop-props-art.js": "application/javascript",
    "desktop-props.js": "application/javascript",
    "desktop-prop-actions.js": "application/javascript",
    "motion-frames.js": "application/javascript",
    "pet.js": "application/javascript",
    "noodles.js": "application/javascript",
    "projection.js": "application/javascript",
}
SPRITES = {
    "desk.png",
    "fidgets.png",
    "gestures.png",
    "kitchen.png",
    "makotsu_idle_front.png",
    "makotsu_walk.png",
    "movement.png",
    "postures.png",
    "relaxed-postures.png",
    "rest.png",
}
SCENE_IMAGES = {
    **{f"assets/makotsu/{name}": "image/png" for name in SPRITES},
    **{
        f"assets/makotsu/{name}.webp": "image/webp"
        for name in ("bedroom-poses", "bedroom-desk", "bed-rise", "washroom", "room-walk")
    },
    **{
        f"assets/bedroom/{name}.webp": "image/webp"
        for name in ("dawn", "day", "dusk", "night-lamp", "night", "bedside", "desk", "washroom")
    },
}
TextTerm = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class PluginForm(Form):
    enabled: bool = Field(strict=True)
    if_revision: int = Field(strict=True, ge=1)


class SkillForm(Form):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    description: str = Field(default="", max_length=240)
    triggers: list[TextTerm] = Field(min_length=1, max_length=12)
    instructions: str = Field(min_length=1, max_length=6000)
    enabled: bool = True
    if_revision: int = Field(ge=0)


def scene_root():
    return SCENE if SCENE.is_dir() else SCENE_SOURCE


def settings_tabs(*, models: bool, storage_active: bool) -> str:
    pages = [("/console/settings?tab=storage", "资料位置", storage_active)]
    if models:
        pages.insert(0, ("/console/settings", "模型 API", not storage_active))
    links = []
    for url, label, active in pages:
        current = ' aria-current="page"' if active else ""
        links.append(f'<a href="{url}"{current}>{label}</a>')
    return f'<nav class="settings-tabs" aria-label="设置分类">{"".join(links)}</nav>'


def mount_console(
    app: FastAPI,
    sessions: ConsoleSessions,
    codec,
    *,
    updates: bool,
    chatgpt: ChatGPTStores | None,
    managed=None,
) -> None:
    repository, settings, clock = sessions.repository, sessions.settings, sessions.clock
    local_launcher = settings.local_console_dir is not None and settings.console_origin is None
    portable_storage = local_launcher and settings.portable_home is not None
    flags = {
        "integrations": settings.integrations_enabled,
        "presentation": settings.life_enabled,
        "updates": updates,
        "local-launcher": local_launcher,
        "portable-storage": portable_storage,
    }
    flags_text = " ".join(f'data-{key}="{int(value)}"' for key, value in flags.items())

    def require_session(request: Request) -> dict:
        result = sessions.session(request)
        if result is None:
            raise ApplicationError(401, "authentication_required")
        return result

    browser = Depends(require_session)
    if portable_storage:
        mount_portable_storage(app, sessions, require_session)
    mount_server_management(app, require_session, repository, clock)
    if settings.life_enabled:
        mount_project_documents(app, repository, require_session, settings.workspace_dir)
        mount_room_activities(app, repository, require_session)
        mount_room_weather(app, repository, clock, require_session)
    if settings.integrations_enabled:
        mount_channel_accounts(app, require_session, repository, settings, managed)
    if chatgpt is not None:
        mount_chatgpt_plan(app, sessions, require_session, chatgpt)

    @app.get("/", include_in_schema=False)
    def root() -> Response:
        return RedirectResponse("/console", status_code=302)

    @app.get("/login", include_in_schema=False)
    def login_page() -> Response:
        return Response(
            ASSETS.joinpath("console-login.html").read_bytes(),
            media_type="text/html",
            headers=WEB_HEADERS,
        )

    @app.post("/console/api/session", include_in_schema=False)
    def sign_in(request: Request, response: Response, form: LoginForm) -> dict:
        return sessions.login(request, response, form)

    @app.post("/console/api/session/local", include_in_schema=False)
    def sign_in_from_launcher(request: Request, response: Response, form: LocalTicket) -> dict:
        response.headers["Cache-Control"] = "no-store"
        return sessions.local_login(request, response, form)

    @app.post("/console/api/application/exit", include_in_schema=False)
    def exit_local_application(request: Request, session: dict = browser) -> dict:
        sessions.require_local_console(request)
        directory = settings.local_console_dir
        assert directory is not None
        (directory / "exit").touch(mode=0o600)
        return {"accepted": True}

    @app.get("/console/api/session", include_in_schema=False)
    def whoami(session: dict = browser) -> dict:
        return {
            "character_id": session["character_id"],
            "release": settings.release_version or version("digital-life"),
        }

    @app.delete("/console/api/session", include_in_schema=False)
    def sign_out(request: Request, response: Response) -> dict:
        return sessions.logout(request, response)

    def view(page: str) -> Response:
        outer = ASSETS.joinpath("console.html").read_text(encoding="utf-8")
        panel = ASSETS.joinpath(f"console-{page}.html").read_text(encoding="utf-8")
        return Response(
            outer.replace("{{PAGE}}", page)
            .replace("{{TITLE}}", PAGES[page])
            .replace("{{FLAGS}}", flags_text)
            .replace("{{CONTENT}}", panel),
            media_type="text/html",
            headers=WEB_HEADERS,
        )

    @app.get("/console", include_in_schema=False)
    def overview() -> Response:
        return view("overview")

    @app.get("/console/{page}", include_in_schema=False)
    def pane(page: str, tab: str = "") -> Response:
        if page == "storage" and portable_storage:
            return RedirectResponse("/console/settings?tab=storage", status_code=302)
        if page in PAGES and page != "overview":
            if page in {"scenes", "projects"} and not settings.life_enabled:
                raise ApplicationError(404, "not_found")
            return view(page)
        if page in {"settings", "accounts", "updates"}:
            available = {
                "settings": settings.integrations_enabled or portable_storage,
                "accounts": settings.integrations_enabled,
                "updates": updates,
            }
            if not available[page]:
                raise ApplicationError(404, "not_found")
            settings_with_storage = page == "settings" and portable_storage
            storage_active = settings_with_storage and (
                tab == "storage" or not settings.integrations_enabled
            )
            selected = ' data-settings-tab="storage"' if storage_active else ""
            legacy = ASSETS.joinpath("settings.html").read_text(encoding="utf-8")
            title = {"settings": "设置", "accounts": "账号与会话", "updates": "应用更新"}[page]
            icon = '<link rel="icon" type="image/png" href="/console/assets/pixel-house.png">'
            styles = '<link rel="stylesheet" href="/console/assets/console.css">'
            scripts = '<script defer src="/console/assets/console-shell.js"></script>'
            markup = (
                legacy.replace("</head>", icon + styles + scripts + "</head>")
                .replace(
                    "<body>",
                    f'<body class="console settings-shell" data-page="{page}" {flags_text}>',
                )
                .replace(
                    "<main>",
                    '<aside id="console-sidebar" aria-label="控制台侧栏"></aside>'
                    f'<main class="console-main" data-console-page="{page}" {flags_text}{selected}>',
                )
                .replace("<h1>接入与存档</h1>", f"<h1>{title}</h1>")
                .replace(
                    "<title>数字生命 · 接入与存档</title>", f"<title>{title} · 数字生命</title>"
                )
            )
            if settings_with_storage:
                tabs = settings_tabs(
                    models=settings.integrations_enabled, storage_active=storage_active
                )
                markup = markup.replace("</header>", "</header>" + tabs, 1)
            if storage_active:
                panel = ASSETS.joinpath("console-storage.html").read_text(encoding="utf-8")
                markup = markup.replace('<section id="models"', panel + '<section id="models"', 1)
            if page == "accounts":
                markup = markup.replace(
                    '<section id="chats"',
                    ASSETS.joinpath("console-accounts.html").read_text(encoding="utf-8")
                    + '<section id="chats"',
                )
                markup = markup.replace(
                    '<select id="account"',
                    '<p id="empty-accounts" class="dim" hidden>等待连接器登记平台账号。</p><select id="account"',
                )
            return Response(markup, media_type="text/html", headers=WEB_HEADERS)
        raise ApplicationError(404, "not_found")

    @app.get("/console/assets/{filename}", include_in_schema=False)
    def asset(filename: str) -> Response:
        files = {
            "console.css": "text/css",
            "console.js": "application/javascript",
            "console-shell.js": "application/javascript",
            "console-scenes.js": "application/javascript",
            "console-storage.js": "application/javascript",
            "console-persona.js": "application/javascript",
            "console-activities.js": "application/javascript",
            "console-diary.js": "application/javascript",
            "console-weather.js": "application/javascript",
            "console-portrait-actions.js": "application/javascript",
            "makotsu-portrait.webp": "image/webp",
            "pixel-house.png": "image/png",
            "scene-idle.webp": "image/webp",
            "console-login.js": "application/javascript",
        }
        if filename not in files:
            raise ApplicationError(404, "not_found")
        return Response(
            ASSETS.joinpath(filename).read_bytes(),
            media_type=files[filename],
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @app.get("/console/scene/{asset:path}", include_in_schema=False)
    def room_asset(asset: str) -> Response:
        root = scene_root()
        media_type = SCENE_IMAGES.get(asset)
        if re.fullmatch(
            r"assets/makotsu/(?:motion-[a-z_]{1,32}|room-walk|pet-walk|pet-interactions|"
            r"pet-night(?:wear|-actions)-(?:coat|underwear|pajamas)(?:-[a-z]{3,7})?)\.webp",
            asset,
        ):
            if root.joinpath(*asset.split("/")).is_file():
                media_type = "image/webp"
        if re.fullmatch(r"assets/objects/[a-z][a-z-]{1,35}\.webp", asset):
            if root.joinpath(*asset.split("/")).is_file():
                media_type = "image/webp"
        if media_type:
            return Response(
                root.joinpath(*asset.split("/")).read_bytes(),
                media_type=media_type,
                headers={"X-Content-Type-Options": "nosniff"},
            )
        if asset not in SCENE_FILES:
            raise ApplicationError(404, "not_found")
        headers = {
            **WEB_HEADERS,
            "Content-Security-Policy": WEB_HEADERS["Content-Security-Policy"].replace(
                "frame-ancestors 'none'", "frame-ancestors 'self'"
            ),
        }
        return Response(
            root.joinpath(asset).read_bytes(), media_type=SCENE_FILES[asset], headers=headers
        )

    @app.get("/console/api/snapshot", include_in_schema=False)
    def snapshot(session: dict = browser) -> dict:
        character = session["character_id"]
        key = {"character": character}
        with repository.read() as connection:
            grant = repository.get_grant(
                connection, character, session["subject_id"], "character.admin"
            )
            state = repository.get_state(connection, character)
            scope = CursorScope(
                session["subject_id"], character, grant["scope_revision"], "console:life"
            )
            life = read_life_page(
                connection,
                character,
                state,
                scope=scope,
                codec=codec,
                now=clock(),
                cursor=None,
                limit=12,
            )
            affect = connection.execute(
                text("SELECT state FROM cognition_state WHERE character_id=:character"),
                key,
            ).scalar_one_or_none()
            life.update(scene_view(connection, character, life, enabled=settings.life_enabled))
            world_now = datetime.fromisoformat(life["world_time"])
            local = world_now.astimezone(ZoneInfo(life["world_timezone"]))
            counts = (
                connection.execute(
                    text("""
                SELECT
                  (SELECT count(*) FROM room_activities
                   WHERE character_id=:character AND lane='primary' AND status='completed'
                     AND completed_at BETWEEN :midnight AND :now) AS activities,
                  (SELECT count(*) FROM memory_records
                   WHERE character_id=:character AND NOT discarded AND deleted_at IS NULL
                     AND valid_from<=:now AND (valid_until IS NULL OR :now<valid_until)
                     AND (effective_until IS NULL OR :now<effective_until)) AS memories
                """),
                    {
                        **key,
                        "now": world_now,
                        "midnight": local.replace(hour=0, minute=0, second=0, microsecond=0),
                    },
                )
                .mappings()
                .one()
            )
            persona = read_persona(connection, character)
            alarm = read_alarm(connection, character)
            morning = (
                next_morning(local)
                if state["sleep_phase"] == "sleeping"
                and state["runtime_status"] == "running"
                and sleep_period(local)
                else None
            )
            return {
                "life": life,
                "mode": state["mode"],
                "display": "desktop" if life["environment"] == "desktop" else "room",
                "profile": {
                    "name": persona["fields"]["name"] if persona else DEFAULT_FIELDS["name"],
                    "revision": persona["revision"] if persona else 0,
                },
                "counts": dict(counts),
                "wake": {
                    "available": "wake" in repository.enabled_commands
                    and enabled(connection, character, SERVER),
                    "alarm_at": utc_text(alarm["wake_at"])
                    if alarm and alarm["status"] == "armed"
                    else None,
                    "morning_at": utc_text(morning) if morning else None,
                },
                "wellbeing": {
                    "affect": {
                        key: affect.get(key)
                        for key in ("mood", "boredom", "pressure", "social_energy")
                    }
                    if affect
                    else None,
                    "body": life["body"],
                },
            }

    @app.get("/console/api/plugins", include_in_schema=False)
    def plugins(session: dict = browser) -> dict:
        with repository.read() as connection:
            return {
                "plugins": [
                    {
                        "plugin_id": key,
                        "name": item[0],
                        "description": item[1],
                        "page": item[2],
                        **read_setting(
                            connection, session["character_id"], key, default_enabled=True
                        ),
                    }
                    for key, item in CONSOLE_PLUGINS.items()
                ]
            }

    @app.put("/console/api/plugins/{plugin_id}", include_in_schema=False)
    def set_plugin(plugin_id: str, form: PluginForm, session: dict = browser) -> dict:
        if plugin_id not in CONSOLE_PLUGINS:
            raise ApplicationError(404, "plugin_not_found")
        with repository.engine.begin() as connection:
            if plugin_id == WORKSPACE:
                # 工作区授权变动与文件提交串行，未开始的旧授权操作不能继续。
                repository.lock_stream(connection, session["character_id"])
            return set_setting(
                connection,
                session["character_id"],
                plugin_id,
                **form.model_dump(),
                now=clock(),
                default_enabled=True,
            )

    @app.get("/console/api/skills", include_in_schema=False)
    def skills(session: dict = browser) -> dict:
        character = session["character_id"]
        with repository.read() as connection:
            require_enabled(connection, character, SKILLS)
            return {
                "skills": [
                    dict(row)
                    for row in connection.execute(
                        text("""
                SELECT skill_id, name, description, triggers, instructions, enabled, revision
                FROM console_skills WHERE character_id=:character ORDER BY name, skill_id
            """),
                        {"character": character},
                    ).mappings()
                ]
            }

    @app.put("/console/api/skills/{skill_id}", include_in_schema=False)
    def save_skill(skill_id: str, form: SkillForm, session: dict = browser) -> dict:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", skill_id) or not form.instructions.strip():
            raise ApplicationError(422, "invalid_skill")
        character = session["character_id"]
        key = {"character": character, "id": skill_id}
        with repository.engine.begin() as connection:
            repository.lock_stream(connection, character)
            require_enabled(connection, character, SKILLS)
            revision = (
                connection.execute(
                    text("""
                SELECT revision FROM console_skills WHERE character_id=:character AND skill_id=:id
            """),
                    key,
                ).scalar_one_or_none()
                or 0
            )
            if revision != form.if_revision:
                raise ApplicationError(409, "console_settings_changed")
            connection.execute(
                text("""
                INSERT INTO console_skills(character_id, skill_id, name, description, triggers, instructions, enabled, revision)
                VALUES (:character, :id, :name, :description, :triggers, :instructions, :enabled, :revision)
                ON CONFLICT (character_id, skill_id) DO UPDATE SET name=EXCLUDED.name,
                    description=EXCLUDED.description, triggers=EXCLUDED.triggers,
                    instructions=EXCLUDED.instructions, enabled=EXCLUDED.enabled, revision=EXCLUDED.revision
            """),
                {**key, **form.model_dump(exclude={"if_revision"}), "revision": revision + 1},
            )
        return {"skill_id": skill_id, "revision": revision + 1}
