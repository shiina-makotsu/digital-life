import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine, RowMapping

from digital_life.contracts import PROFILE
from digital_life.errors import ApplicationError


def utc_text(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class Repository:
    def __init__(
        self,
        engine: Engine,
        enabled_commands: tuple[str, ...] | None = None,
        inbound_kinds: tuple[str, ...] | None = None,
    ):
        self.engine = engine
        self.enabled_commands = (
            tuple(PROFILE["enabled_commands"]) if enabled_commands is None else enabled_commands
        )
        self.inbound_kinds = (
            tuple(PROFILE["inbound_kinds"]) if inbound_kinds is None else inbound_kinds
        )

    @contextmanager
    def read(self) -> Iterator[Connection]:
        with self.engine.connect().execution_options(
            isolation_level="REPEATABLE READ"
        ) as connection:
            with connection.begin():
                yield connection

    @staticmethod
    def get_grant(
        connection: Connection, character: str, subject: str, capability: str
    ) -> RowMapping:
        grant = (
            connection.execute(
                text(
                    "SELECT * FROM actor_grants WHERE character_id = :character AND subject_id = :subject"
                ),
                {"character": character, "subject": subject},
            )
            .mappings()
            .one_or_none()
        )
        if grant is None:
            raise ApplicationError(404, "not_found")
        if capability not in grant["capabilities"]:
            raise ApplicationError(403, "capability_required")
        return grant

    @staticmethod
    def get_state(connection: Connection, character: str) -> RowMapping:
        return (
            connection.execute(
                text("""
            SELECT characters.*, character_streams.high_water, character_streams.retained_through
            FROM characters JOIN character_streams USING (character_id)
            WHERE character_id = :character
            """),
                {"character": character},
            )
            .mappings()
            .one()
        )

    def list_capabilities(self, subject: str) -> set[str]:
        with self.read() as connection:
            values = connection.execute(
                text("SELECT capabilities FROM actor_grants WHERE subject_id = :subject"),
                {"subject": subject},
            ).scalars()
            return {capability for group in values for capability in group}

    @staticmethod
    def list_events(
        connection: Connection,
        character: str,
        grant: RowMapping,
        after: int,
        high_water: int,
        limit: int,
    ) -> list[RowMapping]:
        return list(
            connection.execute(
                text("""
            SELECT * FROM events
            WHERE character_id = :character AND sequence > :after AND sequence <= :high_water
                AND (:admin OR type NOT IN ('wake_alarm.changed', 'observation.recorded'))
                AND (
                    :read_all OR channel_id IS NULL OR
                    (channel_id = :channel AND conversation_id = ANY(CAST(:conversations AS text[])))
                )
            ORDER BY sequence LIMIT :limit
            """),
                {
                    "character": character,
                    "after": after,
                    "high_water": high_water,
                    "read_all": grant["read_all"],
                    "admin": "character.admin" in grant["capabilities"],
                    "channel": grant["channel_id"],
                    "conversations": grant["conversation_ids"],
                    "limit": limit,
                },
            ).mappings()
        )

    @staticmethod
    def lock_stream(connection: Connection, character: str) -> int:
        sequence = connection.execute(
            text(
                "SELECT high_water FROM character_streams WHERE character_id = :character FOR UPDATE"
            ),
            {"character": character},
        ).scalar_one_or_none()
        if sequence is None:
            raise ApplicationError(404, "not_found")
        return sequence

    def record_inbound(
        self, character: str, subject: str, payload: dict, now: datetime
    ) -> tuple[str, bool]:
        with self.engine.begin() as connection:
            position = self.lock_stream(connection, character)
            grant = self.get_grant(connection, character, subject, "channel.inbound")
            if payload["channel_id"] != grant["channel_id"] or (
                payload["conversation_id"] not in grant["conversation_ids"]
            ):
                raise ApplicationError(404, "not_found")
            fields = {
                "character": character,
                "channel": payload["channel_id"],
                "source_event": payload["source_event_id"],
            }
            current = (
                connection.execute(
                    text("""
                SELECT event_id,
                    payload_fingerprint =
                        encode(sha256(convert_to(CAST(:candidate AS jsonb)::text, 'UTF8')), 'hex')
                    AS duplicate
                FROM inbox
                WHERE character_id = :character AND channel_id = :channel AND source_event_id = :source_event
                """),
                    {**fields, "candidate": json.dumps(payload, ensure_ascii=False)},
                )
                .mappings()
                .one_or_none()
            )
            if current is not None:
                if not current["duplicate"]:
                    raise ApplicationError(409, "idempotency_conflict")
                return current["event_id"], True
            if payload["kind"] not in self.inbound_kinds:
                raise ApplicationError(503, "feature_unavailable")
            message_key = sha256(
                payload.get("platform_message_id", payload["source_event_id"]).encode()
            ).hexdigest()
            if len(self.inbound_kinds) > 1:
                self.apply_message_update(connection, character, payload, message_key, now)
            event_id = uuid4().hex
            fields.update(
                {
                    "event_id": event_id,
                    "payload": json.dumps(payload, ensure_ascii=False),
                    "sequence": position + 1,
                    "conversation": payload["conversation_id"],
                    "platform_key": message_key,
                    "update_kind": payload["kind"],
                    "recorded": now,
                    "occurred": datetime.fromisoformat(payload["occurred_at"]),
                }
            )
            connection.execute(
                text("""
                INSERT INTO events (
                    character_id, sequence, event_id, type, source, channel_id,
                    conversation_id, occurred_at, recorded_at, data
                ) VALUES (
                    :character, :sequence, :event_id, 'message.received', 'channel',
                    :channel, :conversation, :occurred, :recorded, CAST(:payload AS jsonb)
                )
                """),
                fields,
            )
            connection.execute(
                text("""
                INSERT INTO inbox (
                    character_id, channel_id, source_event_id, event_id, payload, platform_message_key, update_kind
                ) VALUES (
                    :character, :channel, :source_event, :event_id, CAST(:payload AS jsonb), :platform_key, :update_kind
                )
                """),
                fields,
            )
            connection.execute(
                text("""
                UPDATE character_streams SET high_water = :sequence WHERE character_id = :character
                """),
                fields,
            )
            return event_id, False

    @staticmethod
    def apply_message_update(
        connection: Connection, character: str, payload: dict, message_key: str, now: datetime
    ) -> None:
        from digital_life.memory.store import MemoryStore

        current = list(
            connection.execute(
                text("""
            SELECT e.event_id, e.occurred_at, i.update_kind
            FROM inbox i JOIN events e USING (event_id)
            WHERE i.character_id = :character AND i.channel_id = :channel
              AND e.conversation_id = :conversation AND i.platform_message_key = :platform_key
            ORDER BY e.sequence DESC
        """),
                {
                    "character": character,
                    "channel": payload["channel_id"],
                    "conversation": payload["conversation_id"],
                    "platform_key": message_key,
                },
            ).mappings()
        )
        if not current:
            return
        if payload["kind"] != "deleted" and current[0]["update_kind"] == "deleted":
            raise ApplicationError(409, "inbound_message_deleted")
        occurred_at = datetime.fromisoformat(payload["occurred_at"])
        if payload["kind"] != "deleted" and (
            (payload["kind"] == "created" and current[0]["update_kind"] == "edited")
            or occurred_at < current[0]["occurred_at"]
        ):
            raise ApplicationError(409, "inbound_revision_conflict")
        if payload["kind"] in {"edited", "deleted"}:
            for source in current:
                if source["update_kind"] != "deleted":
                    MemoryStore.invalidate_source(connection, character, source["event_id"], now)

    def submit_command(
        self, character: str, subject: str, key: str, payload: dict, now: datetime
    ) -> str:
        with self.engine.begin() as connection:
            self.lock_stream(connection, character)
            permission = (
                "character.control"
                if payload["type"] in ("set_mode", "force_sleep", "resume")
                else "character.admin"
            )
            self.get_grant(connection, character, subject, permission)
            fields = {"character": character, "subject": subject, "key": key}
            current = (
                connection.execute(
                    text("""
                SELECT operation_id, payload FROM commands
                WHERE character_id = :character AND submitter_id = :subject AND idempotency_key = :key
                """),
                    fields,
                )
                .mappings()
                .one_or_none()
            )
            if current is not None:
                if current["payload"] != payload:
                    raise ApplicationError(409, "idempotency_conflict")
                return current["operation_id"]
            if payload["type"] not in self.enabled_commands:
                raise ApplicationError(503, "feature_unavailable")
            operation_id = uuid4().hex
            fields.update(operation=operation_id, payload=json.dumps(payload), queued_at=now)
            connection.execute(
                text("""
                INSERT INTO commands (
                    character_id, submitter_id, idempotency_key, operation_id, payload, queued_at
                ) VALUES (:character, :subject, :key, :operation, CAST(:payload AS jsonb), :queued_at)
                """),
                fields,
            )
            return operation_id

    def get_operation(self, character: str, subject: str, operation: str) -> dict:
        with self.read() as connection:
            record = (
                connection.execute(
                    text("""
                SELECT operation_id, status, payload, result, error FROM commands
                WHERE character_id = :character AND submitter_id = :subject AND operation_id = :operation
                """),
                    {"character": character, "subject": subject, "operation": operation},
                )
                .mappings()
                .one_or_none()
            )
            if record is None:
                raise ApplicationError(404, "not_found")
            command = record["payload"]["type"]
            capability = (
                "character.control"
                if command in ("set_mode", "force_sleep", "resume")
                else "character.admin"
            )
            self.get_grant(connection, character, subject, capability)
            result = {"operation_id": record["operation_id"], "status": record["status"]}
            for field in ("result", "error"):
                if record[field] is not None:
                    result[field] = record[field]
            return result
