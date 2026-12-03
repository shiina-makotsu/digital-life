import asyncio
import json
from collections.abc import Callable
from datetime import datetime

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.engine import RowMapping
from sqlalchemy.exc import DBAPIError

from digital_life.adapters.storage.repository import Repository, utc_text
from digital_life.cursors import CursorCodec, CursorScope
from digital_life.errors import ApplicationError


def event_view(row: RowMapping, character_id: str) -> dict:
    result = {
        "event_id": row["event_id"],
        "character_id": character_id,
        "schema_version": 1,
        "type": row["type"],
        "source": row["source"],
        "occurred_at": utc_text(row["occurred_at"]),
        "recorded_at": utc_text(row["recorded_at"]),
        "data": row["data"],
    }
    if row["state_revision"] is not None:
        result["state_revision"] = row["state_revision"]
    return result


def mount_stream_route(
    app: FastAPI,
    repository: Repository,
    codec: CursorCodec,
    authenticate: Callable,
    clock: Callable[[], datetime],
    poll_seconds: float,
) -> None:
    def read(
        character: str,
        subject: str,
        after: str | None,
        position: int | None = None,
        permitted_scope: CursorScope | None = None,
    ) -> tuple:
        now = clock()
        with repository.read() as connection:
            grant = repository.get_grant(connection, character, subject, "character.read")
            state = repository.get_state(connection, character)
            scope = CursorScope(subject, character, grant["scope_revision"])
            low, high = state["retained_through"], state["high_water"]
            if permitted_scope is not None and permitted_scope != scope:
                raise ApplicationError(410, "cursor_expired")
            if position is None:
                position = high if after is None else codec.decode(after, scope, now)
            if position is None or not low <= position <= high:
                raise ApplicationError(410, "cursor_expired")
            rows = repository.list_events(connection, character, grant, position, high, 2)
            return scope, now, rows[:1], rows[0]["sequence"] if len(rows) > 1 else high

    @app.get("/v1/characters/{character_id}/event-stream", operation_id="streamCharacterEvents")
    async def stream_character_events(
        character_id: str,
        request: Request,
        after: str | None = Query(default=None, min_length=1),
        last_event: str | None = Header(default=None, alias="Last-Event-ID", min_length=1),
        subject: str = Depends(authenticate),
    ):
        first = await asyncio.to_thread(read, character_id, subject, last_event or after)

        async def frames():
            scope, now, rows, position = first
            quiet = 0.0
            yield ": ready\n\n"
            while not await request.is_disconnected():
                for row in rows:
                    frame_id = codec.encode(scope, row["sequence"], now)
                    data = json.dumps(event_view(row, character_id), ensure_ascii=False)
                    yield f"id: {frame_id}\nevent: character-event\ndata: {data}\n\n"
                    quiet = 0.0
                if not rows:
                    await asyncio.sleep(poll_seconds)
                    quiet += poll_seconds
                    if quiet >= 10:
                        yield ": heartbeat\n\n"
                        quiet = 0.0
                try:
                    _, now, rows, position = await asyncio.to_thread(
                        read,
                        character_id,
                        subject,
                        None,
                        position,
                        scope,
                    )
                except (ApplicationError, DBAPIError):
                    return

        return StreamingResponse(
            frames(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
        )
