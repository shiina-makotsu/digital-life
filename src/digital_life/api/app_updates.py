from collections.abc import Callable
from pathlib import Path

from fastapi import Body, Depends, FastAPI

from digital_life.adapters.storage.repository import Repository
from digital_life.contracts import accepts_schema
from digital_life.errors import ApplicationError
from digital_life.update_records import read_record, update_policy, version_key, write_record

ROUTE = "/v1/characters/{character_id}/application-updates"


def mount_app_updates(
    app: FastAPI, repository: Repository, authenticate: Callable, directory: Path, installed: str
) -> None:
    authenticated = Depends(authenticate)

    def authorize(character_id: str, subject: str) -> None:
        with repository.read() as connection:
            repository.get_grant(connection, character_id, subject, "character.admin")

    def view() -> dict:
        status = read_record(directory / "status.json")
        prepared = read_record(directory / "prepared.json")
        version = prepared.get("version")
        staged = version if version_key(version) > version_key(installed) else None
        available = status.get("available_version")
        available = available if version_key(available) > version_key(installed) else None
        phase = status.get("state", "idle")
        if phase in {"ready", "available"} and not staged and not available:
            phase = "up_to_date"
        return {
            "installed_version": installed,
            "available_version": available,
            "prepared_version": staged,
            "prepared_automatically": bool(staged and prepared.get("automatic")),
            "state": phase,
            "checked_at": status.get("checked_at"),
            "error": status.get("error"),
            **update_policy(directory),
        }

    @app.get(ROUTE, operation_id="getApplicationUpdate")
    def get_update(character_id: str, subject: str = authenticated) -> dict:
        authorize(character_id, subject)
        return view()

    @app.put(ROUTE, operation_id="setApplicationUpdatePolicy")
    def set_policy(character_id: str, body: object = Body(), subject: str = authenticated) -> dict:
        authorize(character_id, subject)
        if not accepts_schema("ApplicationUpdatePolicy", body):
            raise ApplicationError(422, "invalid_request")
        write_record(directory / "policy.json", body)
        return view()

    @app.post(ROUTE, operation_id="requestApplicationUpdate", status_code=202)
    def request_update(
        character_id: str, body: object = Body(), subject: str = authenticated
    ) -> dict:
        authorize(character_id, subject)
        if not accepts_schema("ApplicationUpdateRequest", body):
            raise ApplicationError(422, "invalid_request")
        directory.mkdir(parents=True, exist_ok=True)
        (directory / ("request-" + body["action"])).touch()
        return view()
