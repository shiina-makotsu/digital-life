import asyncio
import logging
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import Body, Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.exceptions import HTTPException

from digital_life.adapters.models.budget import read_daily_usage
from digital_life.adapters.models.chatgpt_portable import ChatGPTStores
from digital_life.adapters.models.live_chat import ConfiguredChat
from digital_life.adapters.models.scene_vision import SceneVision
from digital_life.adapters.storage.database import make_engine, verify_database
from digital_life.adapters.storage.outbox import Outbox
from digital_life.adapters.storage.repository import Repository, utc_text
from digital_life.api.app_updates import mount_app_updates
from digital_life.api.body import mount_body_routes
from digital_life.api.chat_settings import setup_chat_routes
from digital_life.api.console import mount_console
from digital_life.api.console_auth import ConsoleSessions
from digital_life.api.delivery import mount_delivery_routes
from digital_life.api.event_stream import event_view, mount_stream_route
from digital_life.api.memory import mount_memory_routes
from digital_life.api.model_settings import setup_model_routes
from digital_life.api.monitor import mount_monitor
from digital_life.api.observations import mount_observation_route
from digital_life.api.personas import mount_persona_routes
from digital_life.api.portrait_actions import mount_portrait_actions
from digital_life.api.presentation import mount_presentation_routes
from digital_life.api.problem import problem_response
from digital_life.api.scenes import mount_scene_routes
from digital_life.api.social import mount_social_routes
from digital_life.cognition.motivation import goal_projection
from digital_life.cognition.runtime import maintain_memory
from digital_life.config import FIXTURE_CHARACTER, Settings
from digital_life.contracts import OPENAPI, PROFILE, accepts_schema
from digital_life.cursors import CursorCodec, CursorScope
from digital_life.errors import ApplicationError
from digital_life.plugins.channel_accounts import ManagedChannels
from digital_life.plugins.presentation import LIFE_PERMISSION
from digital_life.plugins.weather import refresh_configured_locations
from digital_life.plugins.workspace import export_checkpoint
from digital_life.runtime.control import ControlPlane, LocalLauncher
from digital_life.runtime.store import RuntimeTransaction, alarm_view, read_alarm, world_time_at
from digital_life.update_records import version_key

CHARACTER = "/v1/characters/{character_id}"
LOGGER = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(UTC)


def check_body(schema: str, value: object) -> dict:
    if not accepts_schema(schema, value):
        raise ApplicationError(422, "invalid_request")
    return value


def normalize_inbound(payload: dict) -> dict:
    key_fields = ("channel_id", "conversation_id", "source_event_id")
    if any(len(payload[field].encode()) > 512 for field in key_fields):
        raise ApplicationError(422, "invalid_request")
    content = payload["content"]
    if (
        payload["kind"] == "created"
        and not (content["text"] or "").strip()
        and not content["media_refs"]
        and not content.get("attachment_names")
    ):
        raise ApplicationError(422, "invalid_request")
    normalized = {
        field: payload[field] for field in (*key_fields, "kind", "platform_message_id", "sender_id")
    }
    normalized["occurred_at"] = utc_text(datetime.fromisoformat(payload["occurred_at"]))
    normalized["content"] = {"text": content["text"], "media_refs": content["media_refs"]}
    if content.get("attachment_names"):
        normalized["content"]["attachment_names"] = content["attachment_names"]
    if "reply_to_platform_message_id" in payload:
        normalized["reply_to_platform_message_id"] = payload["reply_to_platform_message_id"]
    return normalized


def create_app(
    settings: Settings,
    *,
    clock: Callable[[], datetime] = utc_now,
    engine: Engine | None = None,
    launch_worker: Callable[[str], None] | None = None,
) -> FastAPI:
    storage_engine = make_engine(settings.database_url) if engine is None else engine
    control_profile = OPENAPI.get("x-w2-profile", PROFILE) if settings.runtime_enabled else PROFILE
    inbound_profile = OPENAPI["x-w5-profile"] if settings.integrations_enabled else PROFILE
    repository = Repository(
        storage_engine,
        tuple(control_profile["enabled_commands"]),
        tuple(inbound_profile["inbound_kinds"]),
    )
    codec = CursorCodec(settings.cursor_key)
    managed = (
        ManagedChannels(repository, settings)
        if settings.integrations_enabled and settings.managed_channel_dir is not None
        else None
    )
    chatgpt_stores = ChatGPTStores(settings) if settings.integrations_enabled else None

    outbox = Outbox(storage_engine, codec)
    local_launcher = LocalLauncher() if launch_worker is None else None

    def maintenance(tx: RuntimeTransaction) -> None:
        if settings.life_enabled:
            maintain_memory(tx.connection, tx.character, tx.now)
            if settings.workspace_dir is not None:
                export_checkpoint(tx, settings.workspace_dir)
        if settings.integrations_enabled:
            outbox.advance(tx, tx.now)

    async def run_control(stop: asyncio.Event) -> None:
        control = ControlPlane(
            storage_engine,
            local_launcher if launch_worker is None else launch_worker,
            alarm_grace=timedelta(seconds=settings.alarm_grace_seconds),
            launch_lease=timedelta(seconds=settings.lease_seconds),
            maintenance=maintenance,
        )
        while not stop.is_set():
            try:
                await asyncio.to_thread(control.tick, clock())
            except DBAPIError:
                LOGGER.warning("Control service will retry its storage operation")
            try:
                await asyncio.wait_for(stop.wait(), settings.poll_seconds)
            except TimeoutError:
                pass

    async def run_weather(stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), 60)
            except TimeoutError:
                try:
                    await asyncio.to_thread(refresh_configured_locations, repository, clock())
                except DBAPIError:
                    LOGGER.warning("Weather service will retry its storage operation")

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        stop = asyncio.Event()
        tasks = []
        try:
            verify_database(storage_engine)
            if chatgpt_stores is not None and chatgpt_stores.uses_vault:
                tasks.append(
                    asyncio.create_task(asyncio.to_thread(chatgpt_stores.recover_on_start))
                )
            if settings.runtime_enabled:
                if settings.boot_local_worker and local_launcher is not None:
                    await asyncio.to_thread(local_launcher, FIXTURE_CHARACTER)
                tasks.append(asyncio.create_task(run_control(stop)))
            if managed is not None:
                tasks.append(asyncio.create_task(managed.run(stop)))
            if settings.life_enabled:
                tasks.append(asyncio.create_task(run_weather(stop)))
            yield
        finally:
            stop.set()
            try:
                if tasks:
                    await asyncio.gather(*tasks)
            finally:
                if local_launcher is not None:
                    await asyncio.to_thread(local_launcher.close)
                if engine is None:
                    storage_engine.dispose()

    app = FastAPI(
        title="Digital Life",
        version=OPENAPI["info"]["version"],
        lifespan=lifespan,
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
    )

    console = ConsoleSessions(repository, settings, clock)

    def authenticated_subject(
        request: Request, authorization: str | None = Header(default=None)
    ) -> str:
        scheme, _, credential = (authorization or "").partition(" ")
        subject = settings.authenticate(credential) if scheme.lower() == "bearer" else None
        if authorization is None and (browser := console.session(request)):
            subject = browser["subject_id"]
        if subject is None:
            raise ApplicationError(401, "authentication_required")
        return subject

    @app.exception_handler(ApplicationError)
    async def app_error(_: Request, error: ApplicationError) -> JSONResponse:
        return problem_response(error)

    @app.exception_handler(RequestValidationError)
    async def bad_request(_: Request, error: RequestValidationError) -> JSONResponse:
        malformed = any(item.get("type") == "json_invalid" for item in error.errors())
        bad_query = any(item.get("loc", (None,))[0] == "query" for item in error.errors())
        status = 400 if malformed or bad_query else 422
        code = "invalid_json" if malformed else "invalid_request"
        return problem_response(ApplicationError(status, code))

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(error.status_code, "http_error")
        result = problem_response(ApplicationError(error.status_code, code))
        if error.headers:
            result.headers.update(error.headers)
        return result

    @app.exception_handler(DBAPIError)
    @app.exception_handler(PoolTimeout)
    async def database_error(_: Request, error: Exception) -> JSONResponse:
        sqlstate = getattr(getattr(error, "orig", None), "sqlstate", None)
        if isinstance(error, PoolTimeout) or (
            isinstance(error, DBAPIError)
            and (
                error.connection_invalidated
                or (sqlstate is None and isinstance(error, OperationalError))
                or (sqlstate or "").startswith("08")
                or sqlstate in {"57P01", "57P02", "57P03", "53300"}
            )
        ):
            return problem_response(ApplicationError(503, "storage_unavailable"))
        raise error

    @app.middleware("http")
    async def prevent_caching(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/v1/capabilities", operation_id="getCapabilities")
    def get_capabilities(subject: str = Depends(authenticated_subject)) -> dict:
        permissions = repository.list_capabilities(subject)
        features = []
        if "character.read" in permissions:
            features += ["state", "events"]
        if {"character.control", "character.admin"} & permissions:
            features.append("control")
        if "channel.inbound" in permissions:
            features.append("chat_inbound")
        if settings.integrations_enabled:
            if "channel.outbound" in permissions:
                features.append("chat_delivery")
            if "sensor.write" in permissions:
                features.append("observations")
        if settings.life_enabled:
            if LIFE_PERMISSION in permissions:
                features.append("life_projection")
            if "character.admin" in permissions:
                features.append("presentation_plugins")
        if update_enabled and "character.admin" in permissions:
            features.append("application_updates")
        return {
            "api_version": OPENAPI["info"]["version"],
            "adapter_protocol": 1,
            "enabled_features": features,
            "enabled_commands": [
                name
                for name in repository.enabled_commands
                if (
                    "character.control"
                    if name in {"set_mode", "force_sleep", "resume"}
                    else "character.admin"
                )
                in permissions
            ],
        }

    @app.get(CHARACTER + "/state", operation_id="getCharacterState")
    def get_character_state(
        character_id: str, subject: str = Depends(authenticated_subject)
    ) -> dict:
        now = clock()
        with repository.read() as connection:
            grant = repository.get_grant(connection, character_id, subject, "character.read")
            state = repository.get_state(connection, character_id)
            scope = CursorScope(subject, character_id, grant["scope_revision"])
            alarm = (
                read_alarm(connection, character_id)
                if settings.runtime_enabled and "character.admin" in grant["capabilities"]
                else None
            )
            goal = goal_projection(connection, character_id) if settings.life_enabled else None
            return {
                "character_id": character_id,
                "state_revision": state["state_revision"],
                "event_cursor": codec.encode(scope, state["high_water"], now),
                "observed_at": utc_text(now),
                "world_time": utc_text(world_time_at(state, now)),
                "world_timezone": state["world_timezone"],
                "runtime_status": state["runtime_status"],
                "mode": state["mode"],
                "sleep": {
                    "phase": state["sleep_phase"],
                    "since": utc_text(state["sleep_since"])
                    if state["sleep_since"] is not None
                    else None,
                    "cause": state["sleep_cause"],
                },
                "activity": state["activity"],
                **({"goal": goal} if goal else {}),
                "wake_alarm": alarm_view(alarm) if alarm is not None else None,
                "last_state_at": utc_text(state["last_state_at"]),
            }

    @app.get(CHARACTER + "/events", operation_id="getCharacterEvents")
    def get_character_events(
        character_id: str,
        subject: str = Depends(authenticated_subject),
        after: str | None = Query(default=None, min_length=1),
        limit: int = Query(default=100, ge=1, le=200),
    ) -> dict:
        now = clock()
        with repository.read() as connection:
            grant = repository.get_grant(connection, character_id, subject, "character.read")
            state = repository.get_state(connection, character_id)
            scope = CursorScope(subject, character_id, grant["scope_revision"])
            minimum, high = state["retained_through"], state["high_water"]
            position = codec.decode(after, scope, now) if after is not None else minimum
            if position is None or not minimum <= position <= high:
                raise ApplicationError(410, "cursor_expired")
            rows = repository.list_events(
                connection, character_id, grant, position, high, limit + 1
            )
            has_more = len(rows) > limit
            rows = rows[:limit]
            cursor_position = rows[-1]["sequence"] if has_more else high
            return {
                "events": [event_view(row, character_id) for row in rows],
                "next_cursor": codec.encode(scope, cursor_position, now),
                "has_more": has_more,
            }

    @app.get(CHARACTER + "/usage", operation_id="getDailyUsage")
    def get_daily_usage(
        character_id: str,
        day: date | None = None,
        subject: str = Depends(authenticated_subject),
    ) -> dict:
        with repository.read() as connection:
            repository.get_grant(connection, character_id, subject, "character.read")
            zone = repository.get_state(connection, character_id)["world_timezone"]
            selected = day or clock().astimezone(ZoneInfo(zone)).date()
            result = read_daily_usage(connection, character_id, selected, zone)
            if not settings.integrations_enabled:
                result.pop("cost_microunits", None)
            return result

    @app.post(CHARACTER + "/messages/inbound", status_code=202, operation_id="receiveMessage")
    def receive_message(
        character_id: str,
        body: object = Body(),
        subject: str = Depends(authenticated_subject),
    ) -> dict:
        payload = normalize_inbound(check_body("InboundMessage", body))
        event_id, duplicate = repository.record_inbound(character_id, subject, payload, clock())
        return {"event_id": event_id, "duplicate": duplicate}

    @app.post(CHARACTER + "/commands", status_code=202, operation_id="submitCharacterCommand")
    def submit_character_command(
        character_id: str,
        body: object = Body(),
        key: str | None = Header(default=None, alias="Idempotency-Key"),
        subject: str = Depends(authenticated_subject),
    ) -> dict:
        if not key or len(key.encode()) > 512:
            raise ApplicationError(400, "invalid_idempotency_key")
        payload = check_body("Command", body)
        operation = repository.submit_command(character_id, subject, key, payload, clock())
        return {
            "operation_id": operation,
            "status_url": str(
                app.url_path_for("get_operation", character_id=character_id, operation_id=operation)
            ),
        }

    @app.get(CHARACTER + "/operations/{operation_id}", operation_id="getOperation")
    def get_operation(
        character_id: str, operation_id: str, subject: str = Depends(authenticated_subject)
    ) -> dict:
        return repository.get_operation(character_id, subject, operation_id)

    if settings.runtime_enabled:

        @app.get(CHARACTER + "/wake-alarms/{alarm_id}", operation_id="getWakeAlarm")
        def get_wake_alarm(
            character_id: str, alarm_id: str, subject: str = Depends(authenticated_subject)
        ) -> dict:
            with repository.read() as connection:
                repository.get_grant(connection, character_id, subject, "character.admin")
                alarm = read_alarm(connection, character_id, alarm_id)
                if alarm is None:
                    raise ApplicationError(404, "wake_alarm_not_found")
                return alarm_view(alarm)

    if settings.integrations_enabled:
        chat_model = (
            ConfiguredChat(
                storage_engine,
                settings.cursor_key,
                settings.model_day_cost,
                settings.model_rate_ceiling,
                settings.persona_path,
            )
            if settings.model_day_cost and settings.model_rate_ceiling
            else None
        )
        mount_delivery_routes(app, storage_engine, authenticated_subject, clock, codec, chat_model)
        mount_stream_route(
            app, repository, codec, authenticated_subject, clock, settings.poll_seconds
        )
        mount_observation_route(app, storage_engine, authenticated_subject, clock)
        app.include_router(
            setup_model_routes(repository, authenticated_subject, settings.cursor_key)
        )
        app.include_router(setup_chat_routes(repository, authenticated_subject, clock))
        app.include_router(mount_memory_routes(repository, authenticated_subject, clock))
        app.include_router(mount_social_routes(repository, authenticated_subject, clock))

    if settings.life_enabled:
        mount_body_routes(app, repository, authenticated_subject, clock)
        mount_presentation_routes(app, repository, codec, authenticated_subject, clock)
        scene_vision = (
            SceneVision(
                storage_engine,
                settings.cursor_key,
                settings.model_day_cost,
                settings.model_rate_ceiling,
            )
            if settings.integrations_enabled
            else None
        )
        mount_scene_routes(app, repository, authenticated_subject, clock, scene_vision)

    update_enabled = settings.update_directory is not None and bool(
        version_key(settings.release_version)
    )
    if update_enabled:
        mount_app_updates(
            app,
            repository,
            authenticated_subject,
            settings.update_directory,
            settings.release_version,
        )
    if settings.integrations_enabled or settings.life_enabled or update_enabled:
        mount_persona_routes(app, repository, authenticated_subject, settings, clock)
        mount_portrait_actions(
            app, repository, authenticated_subject, legacy=settings.persona_path is not None
        )
        mount_monitor(
            app,
            integrations=settings.integrations_enabled,
            presentation=settings.life_enabled,
            updates=update_enabled,
        )
        mount_console(
            app, console, codec, updates=update_enabled, managed=managed, chatgpt=chatgpt_stores
        )

    if managed is not None:
        app.mount("/bridge", managed)

    return app
