from collections.abc import Callable
from datetime import datetime

from fastapi import Body, Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.engine import Engine

from digital_life.adapters.storage.repository import Repository, utc_text
from digital_life.contracts import accepts_schema
from digital_life.errors import ApplicationError
from digital_life.runtime.store import RuntimeTransaction, json_value


def mount_observation_route(
    app: FastAPI,
    engine: Engine,
    authenticate: Callable,
    clock: Callable[[], datetime],
) -> None:
    @app.post(
        "/v1/characters/{character_id}/observations",
        status_code=202,
        operation_id="recordObservation",
    )
    def record_observation(
        character_id: str,
        body: object = Body(),
        subject: str = Depends(authenticate),
    ) -> dict:
        if not accepts_schema("Observation", body):
            raise ApplicationError(422, "invalid_request")
        source = body["source_id"]
        source_event = body["source_event_id"]
        if source != subject:
            raise ApplicationError(404, "not_found")
        if len(source_event.encode()) > 512:
            raise ApplicationError(422, "invalid_request")
        if body["kind"] != "structured":
            raise ApplicationError(422, "unregistered_media")
        payload = {**body, "occurred_at": utc_text(datetime.fromisoformat(body["occurred_at"]))}
        with engine.begin() as connection:
            tx = RuntimeTransaction(connection, character_id, clock())
            Repository.get_grant(connection, character_id, subject, "sensor.write")
            key = {"character": character_id, "source": source, "event": source_event}
            current = (
                connection.execute(
                    text("""
                SELECT event_id, payload FROM observations
                WHERE character_id = :character AND source_id = :source AND source_event_id = :event
            """),
                    key,
                )
                .mappings()
                .one_or_none()
            )
            if current is not None:
                if current["payload"] != payload:
                    raise ApplicationError(409, "idempotency_conflict")
                return {"event_id": current["event_id"], "duplicate": True}
            maximum = connection.execute(
                text("""
                SELECT max(observation_revision) FROM observations
                WHERE character_id = :character AND source_id = :source
            """),
                key,
            ).scalar_one()
            if maximum is not None and payload["observation_revision"] <= maximum:
                raise ApplicationError(409, "observation_revision_conflict")
            event = tx.emit("observation.recorded", payload, source="sensor")
            connection.execute(
                text("""
                INSERT INTO observations (
                    character_id, source_id, source_event_id, observation_revision, event_id, payload
                ) VALUES (:character, :source, :event, :revision, :event_id, CAST(:payload AS jsonb))
            """),
                {
                    **key,
                    "revision": payload["observation_revision"],
                    "event_id": event,
                    "payload": json_value(payload),
                },
            )
            return {"event_id": event, "duplicate": False}
