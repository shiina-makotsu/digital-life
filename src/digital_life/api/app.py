from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from fastapi import Body, Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.exceptions import HTTPException

from digital_life.adapters.storage.database import make_engine, verify_database
from digital_life.adapters.storage.repository import Repository, utc_text
from digital_life.api.problem import problem_response
from digital_life.config import Settings
from digital_life.contracts import OPENAPI, PROFILE, accepts_schema
from digital_life.cursors import CursorCodec, CursorScope
from digital_life.errors import ApplicationError

CHARACTER = "/v1/characters/{character_id}"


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
    ):
        raise ApplicationError(422, "invalid_request")
    normalized = {
        field: payload[field] for field in (*key_fields, "kind", "platform_message_id", "sender_id")
    }
    normalized["occurred_at"] = utc_text(datetime.fromisoformat(payload["occurred_at"]))
    normalized["content"] = {"text": content["text"], "media_refs": content["media_refs"]}
    if "reply_to_platform_message_id" in payload:
        normalized["reply_to_platform_message_id"] = payload["reply_to_platform_message_id"]
    return normalized


def create_app(
    settings: Settings,
    *,
    clock: Callable[[], datetime] = utc_now,
    engine: Engine | None = None,
) -> FastAPI:
    storage_engine = make_engine(settings.database_url) if engine is None else engine
    repository = Repository(storage_engine)
    codec = CursorCodec(settings.cursor_key)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            verify_database(storage_engine)
            yield
        finally:
            if engine is None:
                storage_engine.dispose()

    app = FastAPI(
        title="Digital Life W1",
        version=OPENAPI["info"]["version"],
        lifespan=lifespan,
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
    )

    def authenticated_subject(authorization: str | None = Header(default=None)) -> str:
        scheme, _, credential = (authorization or "").partition(" ")
        subject = settings.authenticate(credential) if scheme.lower() == "bearer" else None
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
        if "character.control" in permissions:
            features.append("control")
        if "channel.inbound" in permissions:
            features.append("chat_inbound")
        return {
            "api_version": OPENAPI["info"]["version"],
            "adapter_protocol": 1,
            "enabled_features": features,
            "enabled_commands": PROFILE["enabled_commands"]
            if "character.control" in permissions
            else [],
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
            return {
                "character_id": character_id,
                "state_revision": state["state_revision"],
                "event_cursor": codec.encode(scope, state["high_water"], now),
                "observed_at": utc_text(now),
                "world_time": utc_text(max(now, state["world_anchor"])),
                "world_timezone": state["world_timezone"],
                "runtime_status": state["runtime_status"],
                "mode": state["mode"],
                "sleep": {
                    "phase": "forced_sleep",
                    "since": utc_text(state["sleep_since"]),
                    "cause": "manual",
                },
                "activity": None,
                "wake_alarm": None,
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
                "events": [
                    {
                        "event_id": row["event_id"],
                        "character_id": character_id,
                        "schema_version": 1,
                        "type": row["type"],
                        "source": row["source"],
                        "occurred_at": utc_text(row["occurred_at"]),
                        "recorded_at": utc_text(row["recorded_at"]),
                        "data": row["data"],
                    }
                    for row in rows
                ],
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
        return {
            "day": selected.isoformat(),
            "timezone": zone,
            "call_count": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cached_input_tokens": 0,
            "unreported_call_count": 0,
        }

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

    return app
