"""Owner views over recorded activity contents and operations."""

from datetime import date

from fastapi import Depends, FastAPI, Query, Response
from sqlalchemy import text

from digital_life.adapters.storage.repository import utc_text
from digital_life.errors import ApplicationError
from digital_life.world.diary import diary_content, diary_page


def mount_room_activities(app: FastAPI, repository, require_session) -> None:
    browser = Depends(require_session)

    @app.get("/console/api/diary", include_in_schema=False)
    def diary(response: Response, day: date | None = None, session: dict = browser) -> dict:
        response.headers["Cache-Control"] = "no-store"
        character = session["character_id"]
        with repository.read() as connection:
            repository.get_grant(connection, character, session["subject_id"], "character.admin")
            page = diary_page(connection, character, day=day)
            state = repository.get_state(connection, character)
            activity = state["activity"] or {}
            reading = None
            if activity.get("kind") == "read_diary" and activity["status"] == "running":
                content = connection.execute(
                    text("""
                        SELECT content FROM room_activities
                        WHERE character_id=:character AND activity_id=:activity
                            AND status='running'
                    """),
                    {"character": character, "activity": activity["activity_id"]},
                ).scalar_one_or_none()
                if content is not None:
                    reading = {
                        "diary_day": content["diary_day"],
                        "diary_revision": content["diary_revision"],
                    }
            nearby = (
                connection.execute(
                    text("""
                    SELECT MAX(entry_day) FILTER (WHERE entry_day<:day) AS previous_day,
                           MIN(entry_day) FILTER (WHERE entry_day>:day) AS next_day
                    FROM life_diary_revisions WHERE character_id=:character
                """),
                    {
                        "character": character,
                        "day": day or (page["entry_day"] if page else date.min),
                    },
                )
                .mappings()
                .one()
            )
            return {
                "entry": {
                    **diary_content(page),
                    "finalized": page["finalized"],
                    "recorded_at": utc_text(page["recorded_at"]),
                }
                if page
                else None,
                "reading": reading,
                **nearby,
            }

    @app.get("/console/api/activities", include_in_schema=False)
    def recent_activities(
        response: Response,
        before: str | None = Query(default=None, pattern=r"^[a-f0-9]{32}$"),
        session: dict = browser,
    ) -> dict:
        response.headers["Cache-Control"] = "no-store"
        key = {"character": session["character_id"], "before": before}
        with repository.read() as connection:
            repository.get_grant(
                connection, key["character"], session["subject_id"], "character.admin"
            )
            rows = (
                connection.execute(
                    text("""
                SELECT activity_id, kind, status, started_at, completed_at
                FROM room_activities AS activity
                WHERE character_id=:character AND (CAST(:before AS text) IS NULL OR
                    (started_at, activity_id) < (SELECT started_at, activity_id FROM room_activities
                        WHERE character_id=:character AND activity_id=:before))
                ORDER BY started_at DESC, activity_id DESC LIMIT 21
            """),
                    key,
                )
                .mappings()
                .all()
            )
        return {
            "activities": [
                {
                    **row,
                    "started_at": utc_text(row["started_at"]),
                    "completed_at": utc_text(row["completed_at"]) if row["completed_at"] else None,
                }
                for row in rows[:20]
            ],
            "has_more": len(rows) > 20,
        }

    @app.get("/console/api/activities/{activity_id}", include_in_schema=False)
    def activity_detail(activity_id: str, response: Response, session: dict = browser) -> dict:
        response.headers["Cache-Control"] = "no-store"
        key = {"character": session["character_id"], "activity": activity_id}
        with repository.read() as connection:
            repository.get_grant(
                connection, key["character"], session["subject_id"], "character.admin"
            )
            row = (
                connection.execute(
                    text("""
                SELECT kind, status, result_summary, content FROM room_activities
                WHERE character_id=:character AND activity_id=:activity
            """),
                    key,
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise ApplicationError(404, "activity_not_found")
            records = connection.execute(
                text("""
                SELECT occurred_at, data FROM events WHERE character_id=:character
                    AND type='room.operation_recorded' AND channel_id IS NULL
                    AND data->>'activity_id'=:activity ORDER BY sequence LIMIT 100
            """),
                key,
            ).mappings()
            operations = [
                {
                    "at": utc_text(record["occurred_at"]),
                    "location": record["data"].get("location_name"),
                    "phase": record["data"]["phase"],
                    "result": record["data"]["result"],
                }
                for record in records
            ]
        return {**row, "operations": operations}
