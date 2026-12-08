import json
from collections.abc import Mapping
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from digital_life.adapters.storage.repository import Repository, utc_text
from digital_life.errors import ApplicationError

ALARM_COMMANDS = ("set_wake_alarm", "cancel_wake_alarm")
JSON_COLUMNS = {"activity"}


def json_value(value: object) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False)


def world_time_at(state: Mapping, now: datetime) -> datetime:
    return max(now, state["world_anchor"], state["settled_at"] or now)


def alarm_view(row) -> dict:
    result = {
        "alarm_id": row["alarm_id"],
        "wake_at": utc_text(row["wake_at"]),
        "status": row["status"],
    }
    if row["resolved_at"] is not None:
        result["resolved_at"] = utc_text(row["resolved_at"])
    return result


def read_alarm(connection: Connection, character: str, alarm_id: str | None = None):
    return (
        connection.execute(
            text("""
        SELECT * FROM wake_alarms WHERE character_id = :character
          AND (CAST(:alarm_id AS text) IS NULL OR alarm_id = :alarm_id)
        ORDER BY alarm_order DESC LIMIT 1
    """),
            {"character": character, "alarm_id": alarm_id},
        )
        .mappings()
        .one_or_none()
    )


class RuntimeTransaction:
    def __init__(self, connection: Connection, character: str, now: datetime):
        self.connection = connection
        self.character = character
        self.position = Repository.lock_stream(connection, character)
        self.state = dict(Repository.get_state(connection, character))
        self.now = max(now, self.state["settled_at"] or self.state["world_anchor"]).astimezone(UTC)

    def write(self, **changes) -> None:
        # Columns come from code-owned transitions, never from requests.
        assignments = []
        for key, value in changes.items():
            if key in JSON_COLUMNS:
                changes[key] = json_value(value)
                assignments.append(f"{key} = CAST(:{key} AS jsonb)")
            else:
                assignments.append(f"{key} = :{key}")
        self.connection.execute(
            text(
                "UPDATE characters SET "
                + ", ".join(assignments)
                + " WHERE character_id = :character"
            ),
            {"character": self.character, **changes},
        )
        for key, value in changes.items():
            self.state[key] = (
                json.loads(value) if key in JSON_COLUMNS and value is not None else value
            )

    def change(self, **changes) -> int:
        next_revision = self.state["state_revision"] + 1
        self.write(
            state_revision=next_revision, last_state_at=self.now, settled_at=self.now, **changes
        )
        return next_revision

    def set_runtime_status(self, status: str, **changes) -> None:
        if status == self.state["runtime_status"]:
            if changes:
                self.write(**changes)
            return
        # A runtime handoff does not invalidate the character revision pinned by a wake command.
        self.write(runtime_status=status, **changes)
        self.emit("runtime.status_changed", {"status": status}, self.state["state_revision"])

    def emit(
        self,
        kind: str,
        data: dict,
        revision: int | None = None,
        source: str = "runtime",
        *,
        channel_id: str | None = None,
        conversation_id: str | None = None,
    ) -> str:
        self.position += 1
        fields = {
            "character": self.character,
            "sequence": self.position,
            "event": uuid4().hex,
            "kind": kind,
            "now": self.now,
            "revision": revision,
            "source": source,
            "data": json_value(data),
            "channel": channel_id,
            "conversation": conversation_id,
        }
        self.connection.execute(
            text("""
            INSERT INTO events (
                character_id, sequence, event_id, type, source, occurred_at, recorded_at, data,
                state_revision, channel_id, conversation_id
            ) VALUES (
                :character, :sequence, :event, :kind, :source, :now, :now, CAST(:data AS jsonb),
                :revision, :channel, :conversation
            )
        """),
            fields,
        )
        self.connection.execute(
            text("""
            UPDATE character_streams SET high_water = :sequence WHERE character_id = :character
        """),
            fields,
        )

        return fields["event"]

    def queued(self, types: tuple[str, ...]):
        return (
            self.connection.execute(
                text("""
            SELECT operation_id, submitter_id, payload FROM commands
            WHERE character_id = :character AND status = 'queued'
              AND payload->>'type' = ANY(CAST(:types AS text[]))
            ORDER BY command_order LIMIT 1
        """),
                {"character": self.character, "types": list(types)},
            )
            .mappings()
            .one_or_none()
        )

    def authorize(self, command) -> None:
        payload = command["payload"]
        capability = (
            "character.control"
            if payload["type"] in ("set_mode", "force_sleep", "resume")
            else "character.admin"
        )
        Repository.get_grant(self.connection, self.character, command["submitter_id"], capability)
        if "if_revision" in payload and payload["if_revision"] != self.state["state_revision"]:
            raise ApplicationError(409, "version_conflict")

    def complete(self, command, result: dict | None = None, error: ApplicationError | None = None):
        problem = (
            None
            if error is None
            else {
                "type": "about:blank",
                "title": error.code.replace("_", " "),
                "status": error.status,
                "code": error.code,
            }
        )
        self.connection.execute(
            text("""
            UPDATE commands SET status = :status, result = CAST(:result AS jsonb),
                error = CAST(:error AS jsonb)
            WHERE character_id = :character AND operation_id = :operation AND status = 'queued'
        """),
            {
                "character": self.character,
                "operation": command["operation_id"],
                "status": "succeeded" if error is None else "failed",
                "result": json_value(result),
                "error": json_value(problem),
            },
        )

    def sleep(
        self, phase: str, cause: str | None = None, *, estimated_since: datetime | None = None
    ) -> None:
        previous = self.state["sleep_phase"]
        if (previous, self.state["sleep_cause"]) == (phase, cause):
            return
        if phase == "awake":
            self.connection.execute(
                text("""
                INSERT INTO sleep_settlements (character_id, cycle_id, started_at, ended_at)
                VALUES (:character, :cycle, :since, :now) ON CONFLICT DO NOTHING
            """),
                {
                    "character": self.character,
                    "cycle": self.state["sleep_cycle"],
                    "since": self.state["sleep_since"],
                    "now": self.now,
                },
            )
            since = cycle = None
        elif previous == "awake":
            since, cycle = estimated_since or self.now, uuid4().hex
        else:
            since, cycle = self.state["sleep_since"], self.state["sleep_cycle"]
        activity = self.state["activity"]
        paused = phase != "awake" and activity and activity["status"] == "running"
        if paused:
            self.connection.execute(
                text("""
                    UPDATE room_activities SET paused_at=:now
                    WHERE character_id=:character AND activity_id=:activity
                      AND status='running' AND paused_at IS NULL
                """),
                {"now": since, "character": self.character, "activity": activity["activity_id"]},
            )
            activity = {**activity, "status": "paused"}
        revision = self.change(
            sleep_phase=phase,
            sleep_cause=cause,
            sleep_since=since,
            sleep_cycle=cycle,
            activity=activity,
        )
        self.emit(
            "sleep.changed",
            {
                "phase": phase,
                "cause": cause,
                "start_estimated": cause == "unexpected_stop",
            },
            revision,
        )
        if paused:
            self.emit("activity.changed", activity, revision)

    def set_alarm(self, wake_at: datetime) -> dict:
        if wake_at < self.now:
            raise ApplicationError(422, "wake_alarm_in_past")
        current = read_alarm(self.connection, self.character)
        if current and current["status"] == "armed":
            self.resolve_alarm(current, "cancelled")
        row = (
            self.connection.execute(
                text("""
            INSERT INTO wake_alarms (character_id, alarm_id, wake_at, status)
            VALUES (:character, :alarm, :wake_at, 'armed') RETURNING *
        """),
                {"character": self.character, "alarm": uuid4().hex, "wake_at": wake_at},
            )
            .mappings()
            .one()
        )
        result = alarm_view(row)
        self.emit("wake_alarm.changed", result, source="control")
        return result

    def resolve_alarm(self, alarm, status: str) -> dict:
        row = (
            self.connection.execute(
                text("""
            UPDATE wake_alarms SET status = :status, resolved_at = :now
            WHERE character_id = :character AND alarm_id = :alarm AND status = 'armed'
            RETURNING *
        """),
                {
                    "character": self.character,
                    "alarm": alarm["alarm_id"],
                    "now": self.now,
                    "status": status,
                },
            )
            .mappings()
            .one()
        )
        result = alarm_view(row)
        self.emit("wake_alarm.changed", result, source="control")
        return result
