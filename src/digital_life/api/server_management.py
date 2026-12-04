"""内置服务器管理插件的网页接口，复用角色控制和调用预算。"""

from time import monotonic

from fastapi import Body, Depends, Header
from pydantic import Field
from sqlalchemy import text

from digital_life.adapters.models.policy import POLICIES
from digital_life.adapters.storage.model_limits import model_limits
from digital_life.api.model_settings import Form
from digital_life.contracts import accepts_schema
from digital_life.errors import ApplicationError
from digital_life.plugins.console import SERVER, require_enabled

COMMANDS = {"set_mode", "force_sleep", "wake", "prepare_shutdown"}


class LimitForm(Form):
    max_calls_per_round: int = Field(strict=True, ge=1, le=32)
    if_revision: int = Field(ge=1)


def mount_server_management(app, require_session, repository, clock) -> None:
    started = monotonic()
    browser = Depends(require_session)

    @app.get("/console/api/server", include_in_schema=False)
    def server_status(session: dict = browser) -> dict:
        character = session["character_id"]
        with repository.read() as connection:
            require_enabled(connection, character, SERVER)
            state = repository.get_state(connection, character)
            limits = model_limits(connection, character)
            return {
                **limits,
                "mode": state["mode"],
                "runtime_status": state["runtime_status"],
                "sleep_phase": state["sleep_phase"],
                "uptime_seconds": int(monotonic() - started),
                "background_max_calls": min(
                    limits["max_calls_per_round"], POLICIES[state["mode"]].background_steps
                ),
                "commands": [name for name in repository.enabled_commands if name in COMMANDS],
            }

    @app.put("/console/api/server/limits", include_in_schema=False)
    def save_limits(form: LimitForm, session: dict = browser) -> dict:
        character = session["character_id"]
        with repository.engine.begin() as connection:
            repository.lock_stream(connection, character)
            require_enabled(connection, character, SERVER)
            previous = model_limits(connection, character)
            if previous["revision"] != form.if_revision:
                raise ApplicationError(409, "console_settings_changed")
            if previous["max_calls_per_round"] != form.max_calls_per_round:
                connection.execute(
                    text("""
                    INSERT INTO console_runtime_limits(character_id, max_calls_per_round, revision)
                    VALUES (:character, :value, :revision)
                    ON CONFLICT (character_id) DO UPDATE SET max_calls_per_round=EXCLUDED.max_calls_per_round,
                        revision=EXCLUDED.revision
                """),
                    {
                        "character": character,
                        "value": form.max_calls_per_round,
                        "revision": previous["revision"] + 1,
                    },
                )
            return model_limits(connection, character)

    @app.post("/console/api/server/commands", status_code=202, include_in_schema=False)
    def server_command(
        body: object = Body(),
        key: str | None = Header(default=None, alias="Idempotency-Key"),
        session: dict = browser,
    ) -> dict:
        if not key or len(key.encode()) > 512:
            raise ApplicationError(400, "invalid_idempotency_key")
        if not accepts_schema("Command", body) or body["type"] not in {
            "set_mode",
            "force_sleep",
            "wake",
            "prepare_shutdown",
        }:
            raise ApplicationError(422, "invalid_request")
        character = session["character_id"]
        with repository.read() as connection:
            require_enabled(connection, character, SERVER)
        operation = repository.submit_command(character, session["subject_id"], key, body, clock())
        return {
            "status_url": str(
                app.url_path_for("get_operation", character_id=character, operation_id=operation)
            )
        }
