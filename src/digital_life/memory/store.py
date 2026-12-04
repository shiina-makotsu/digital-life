"""Conversation-scoped memory backed by immutable event identifiers."""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from digital_life.adapters.storage.repository import Repository
from digital_life.errors import ApplicationError
from digital_life.memory.types import (
    BoundMemory,
    CueReference,
    MemoryDraft,
    MemoryRecord,
    MemoryReference,
    MemoryScope,
)

MAX_SUMMARY_CHARS = 600
MAX_NEXT_STEP_CHARS = 240


def _require_scope(connection: Connection, scope: MemoryScope, capability: str):
    grant = Repository.get_grant(connection, scope.character_id, scope.subject_id, capability)
    if not grant["read_all"] and (
        scope.channel_id != grant["channel_id"]
        or scope.conversation_id not in grant["conversation_ids"]
    ):
        raise ApplicationError(404, "not_found")
    return grant


def _scope_params(scope: MemoryScope) -> dict:
    return {
        "character": scope.character_id,
        "channel": scope.channel_id,
        "conversation": scope.conversation_id,
    }


def _validate_draft(draft: MemoryDraft) -> None:
    if (
        not 1 <= len(set(draft.sources)) <= 8
        or not draft.summary.strip()
        or len(draft.summary) > MAX_SUMMARY_CHARS
        or len(draft.next_step or "") > MAX_NEXT_STEP_CHARS
        or (draft.project_id is None) != (draft.project_version is None)
        or (draft.project_version is not None and draft.project_version < 1)
        or (
            draft.kind == "fact"
            and (
                not draft.fact_key
                or (not draft.project_id and draft.category not in ("preference", "behavior"))
                or draft.evidence_kind == "hypothesis"
            )
        )
        or (draft.category is None) != (draft.person_id is None)
        or draft.kind not in ("episode", "trigger", "fact")
        or draft.evidence_kind not in ("observed", "confirmed", "hypothesis")
        or not draft.summarizer_version
    ):
        raise ApplicationError(422, "invalid_memory")


def _fingerprint(draft: MemoryDraft, supersedes_id: str | None = None) -> str:
    return hashlib.sha256(
        json.dumps(
            [
                sorted(set(draft.sources)),
                draft.summarizer_version,
                draft.kind,
                draft.project_id,
                draft.project_version,
                draft.fact_key,
                *([draft.category, draft.person_id] if draft.category else []),
                supersedes_id,
            ],
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def _redact_raw(connection: Connection, character_id: str, event_id: str) -> None:
    params = {"character": character_id, "event": event_id}
    connection.execute(
        text("""
        UPDATE events SET data = jsonb_build_object('raw_available', false, 'kind', data->'kind')
        WHERE character_id = :character AND event_id = :event AND type = 'message.received'
    """),
        params,
    )
    connection.execute(
        text("""
        UPDATE inbox SET payload = '{}'::jsonb
        WHERE character_id = :character AND event_id = :event
    """),
        params,
    )
    connection.execute(
        text("""
        UPDATE memory_sources SET learning_anchor=NULL, learning_note=NULL
        WHERE character_id=:character AND event_id=:event
        """),
        params,
    )

    # 供应商返回的思考也是原文衍生物，原来信撤回或原文到期时一并清理。
    connection.execute(
        text("""
        DELETE FROM delivery_reasoning r USING deliveries d
        WHERE r.character_id=d.character_id AND r.delivery_id=d.delivery_id
          AND d.character_id=:character AND d.memory_binding #>> '{cue,event_id}'=:event
        """),
        params,
    )


@dataclass(frozen=True)
class MemoryStore:
    raw_retention: timedelta = timedelta(days=7)

    def __post_init__(self) -> None:
        if self.raw_retention <= timedelta(0):
            raise ValueError("raw_retention must be positive")

    def _register_source(self, connection: Connection, scope: MemoryScope, event_id: str):
        result = (
            connection.execute(
                text("""
            SELECT e.recorded_at, e.type, s.source_revision, s.deleted_at
            FROM events e LEFT JOIN memory_sources s USING (character_id, event_id)
            WHERE e.character_id = :character AND e.event_id = :event
              AND e.channel_id = :channel AND e.conversation_id = :conversation
        """),
                {**_scope_params(scope), "event": event_id},
            )
            .mappings()
            .one_or_none()
        )
        if result is None or result["deleted_at"] is not None:
            raise ApplicationError(404, "memory_source_not_found")
        if result["source_revision"] is not None:
            return result["source_revision"]
        expires = (
            result["recorded_at"] + self.raw_retention
            if result["type"] == "message.received"
            else None
        )
        connection.execute(
            text("""
            INSERT INTO memory_sources (event_id, character_id, raw_expires_at)
            VALUES (:event, :character, :expires)
        """),
            {"event": event_id, "character": scope.character_id, "expires": expires},
        )
        return 1

    @staticmethod
    def _duplicate(connection: Connection, scope: MemoryScope, fingerprint: str):
        return (
            connection.execute(
                text("""
            SELECT record_id, revision, deleted_at FROM memory_records
            WHERE character_id = :character AND channel_id = :channel
              AND conversation_id = :conversation AND fingerprint = :fingerprint
        """),
                {**_scope_params(scope), "fingerprint": fingerprint},
            )
            .mappings()
            .one_or_none()
        )

    def _insert(
        self,
        connection: Connection,
        scope: MemoryScope,
        draft: MemoryDraft,
        now: datetime,
        *,
        fingerprint: str,
        revision: int = 1,
        supersedes_id: str | None = None,
    ) -> MemoryReference:
        versions = {
            event_id: self._register_source(connection, scope, event_id)
            for event_id in sorted(set(draft.sources))
        }
        record_id = uuid4().hex
        connection.execute(
            text("""
            INSERT INTO memory_records (
                record_id, character_id, channel_id, conversation_id, project_id, project_label,
                project_version, kind, evidence_kind, fact_key, summary, next_step, revision,
                valid_from, supersedes_id, summarizer_version, fingerprint, person_id, category,
                memory_value, plan_state, resume_at, effective_until, evidence_at
            ) VALUES (
                :record, :character, :channel, :conversation, :project, :label,
                :version, :kind, :evidence_kind, :fact_key, :summary, :next_step, :revision,
                :now, :supersedes, :summarizer, :fingerprint, :person, :category, :value,
                :plan_state, :resume, :effective_until, :evidence_at
            )
        """),
            {
                **_scope_params(scope),
                "record": record_id,
                "project": draft.project_id,
                "version": draft.project_version,
                "label": draft.project_label,
                "kind": draft.kind,
                "evidence_kind": draft.evidence_kind,
                "fact_key": draft.fact_key,
                "summary": draft.summary,
                "next_step": draft.next_step,
                "revision": revision,
                "now": now,
                "supersedes": supersedes_id,
                "summarizer": draft.summarizer_version,
                "fingerprint": fingerprint,
                "person": draft.person_id,
                "category": draft.category,
                "value": draft.memory_value,
                "plan_state": draft.plan_state,
                "resume": draft.resume_at,
                "effective_until": draft.effective_until,
                "evidence_at": draft.evidence_at,
            },
        )
        connection.execute(
            text("""
            INSERT INTO memory_evidence (record_id, event_id, source_revision)
            VALUES (:record, :event, :revision)
        """),
            [
                {"record": record_id, "event": event_id, "revision": version}
                for event_id, version in versions.items()
            ],
        )
        return MemoryReference(record_id, revision)

    def remember(
        self, connection: Connection, scope: MemoryScope, draft: MemoryDraft, now: datetime
    ) -> MemoryReference:
        _validate_draft(draft)
        Repository.lock_stream(connection, scope.character_id)
        _require_scope(connection, scope, "character.control")
        fingerprint = _fingerprint(draft)
        prior = self._duplicate(connection, scope, fingerprint)
        if prior is not None:
            if prior["deleted_at"] is not None:
                raise ApplicationError(409, "memory_source_revoked")
            return MemoryReference(prior["record_id"], prior["revision"])
        if draft.kind == "fact":
            existing = connection.execute(
                text("""
                SELECT record_id FROM memory_records
                WHERE character_id = :character AND channel_id = :channel
                  AND conversation_id = :conversation AND project_id = :project
                  AND project_version = :version AND fact_key = :fact_key AND kind = 'fact'
                  AND valid_until IS NULL AND deleted_at IS NULL
            """),
                {
                    **_scope_params(scope),
                    "project": draft.project_id,
                    "version": draft.project_version,
                    "fact_key": draft.fact_key,
                },
            ).scalar_one_or_none()
            if existing:
                raise ApplicationError(409, "memory_correction_required")
        with connection.begin_nested():
            return self._insert(connection, scope, draft, now, fingerprint=fingerprint)

    def correct(
        self,
        connection: Connection,
        scope: MemoryScope,
        prior: MemoryReference,
        draft: MemoryDraft,
        now: datetime,
    ) -> MemoryReference:
        _validate_draft(draft)
        Repository.lock_stream(connection, scope.character_id)
        _require_scope(connection, scope, "character.control")
        fingerprint = _fingerprint(draft, prior.record_id)
        duplicate = self._duplicate(connection, scope, fingerprint)
        if duplicate and duplicate["deleted_at"] is None:
            return MemoryReference(duplicate["record_id"], duplicate["revision"])
        record = (
            connection.execute(
                text("""
            SELECT kind, project_id, project_version, fact_key, revision, valid_from
            FROM memory_records WHERE character_id = :character AND channel_id = :channel
              AND conversation_id = :conversation AND record_id = :record AND valid_until IS NULL
              AND deleted_at IS NULL
        """),
                {**_scope_params(scope), "record": prior.record_id},
            )
            .mappings()
            .one_or_none()
        )
        if (
            not record
            or record["kind"] != "fact"
            or record["revision"] != prior.revision
            or record["project_id"] != draft.project_id
            or record["project_version"] != draft.project_version
            or record["fact_key"] != draft.fact_key
            or draft.kind != "fact"
            or draft.evidence_kind != "confirmed"
            or now < record["valid_from"]
        ):
            raise ApplicationError(409, "memory_revision_conflict")
        with connection.begin_nested():
            connection.execute(
                text("""
                UPDATE memory_records SET valid_until = :now WHERE record_id = :record
            """),
                {"record": prior.record_id, "now": now},
            )
            return self._insert(
                connection,
                scope,
                draft,
                now,
                fingerprint=fingerprint,
                revision=prior.revision + 1,
                supersedes_id=prior.record_id,
            )

    def visible(
        self,
        connection: Connection,
        scope: MemoryScope,
        now: datetime,
        *,
        project_id: str | None = None,
        project_version: int | None = None,
        as_of: datetime | None = None,
        limit: int = 50,
        resumable_only: bool = False,
        person_id: str | None = None,
    ) -> list[MemoryRecord]:
        _require_scope(connection, scope, "character.read")
        return self._visible(
            connection,
            scope,
            now,
            project_id,
            project_version,
            as_of,
            limit,
            resumable_only=resumable_only,
            person_id=person_id,
        )

    @staticmethod
    def _visible(
        connection: Connection,
        scope: MemoryScope,
        now: datetime,
        project_id: str | None,
        project_version: int | None,
        as_of: datetime | None,
        limit: int,
        references: tuple[str, ...] | None = None,
        resumable_only: bool = False,
        person_id: str | None = None,
    ) -> list[MemoryRecord]:
        rows = connection.execute(
            text("""
            SELECT r.*, array_agg(e.event_id ORDER BY e.event_id) AS event_ids
            FROM memory_records r JOIN memory_evidence e USING (record_id)
            JOIN memory_sources s ON e.event_id = s.event_id
            WHERE r.character_id = :character AND r.channel_id = :channel
              AND r.conversation_id = :conversation AND r.deleted_at IS NULL
              AND r.evidence_kind != 'hypothesis'
              AND r.valid_from <= :effective
              AND (r.valid_until IS NULL OR r.valid_until > :effective)
              AND (r.effective_until IS NULL OR r.effective_until > :effective)
              AND (CAST(:person AS text) IS NULL OR r.person_id IS NULL OR r.person_id = :person)
              AND (CAST(:project AS text) IS NULL OR r.project_id = :project)
              AND (CAST(:version AS bigint) IS NULL OR r.project_version = :version)
              AND (CAST(:ids AS text[]) IS NULL OR r.record_id = ANY(CAST(:ids AS text[])))
              AND (NOT :resumable_only OR (r.project_id IS NOT NULL AND r.next_step IS NOT NULL
                   AND r.next_step <> ''))
            GROUP BY r.record_id
            HAVING bool_and(s.deleted_at IS NULL AND s.source_revision = e.source_revision)
            ORDER BY r.valid_from DESC, r.record_id LIMIT :limit
        """),
            {
                **_scope_params(scope),
                "effective": min(as_of, now) if as_of is not None else now,
                "project": project_id,
                "version": project_version,
                "limit": min(max(1, limit), 100),
                "ids": list(references) if references is not None else None,
                "resumable_only": resumable_only,
                "person": person_id,
            },
        ).mappings()
        return [
            MemoryRecord(
                MemoryReference(row["record_id"], row["revision"]),
                tuple(row["event_ids"]),
                row["summary"],
                row["project_id"],
                row["project_label"],
                row["project_version"],
                row["evidence_kind"],
                row["next_step"],
                row["valid_from"],
                row["person_id"],
                row["category"],
                "active"
                if row["plan_state"] == "paused"
                and row["resume_at"] is not None
                and row["resume_at"] <= now
                else row["plan_state"],
                row["resume_at"],
            )
            for row in rows
        ]

    def bind(
        self,
        connection: Connection,
        scope: MemoryScope,
        records: tuple[MemoryReference, ...],
        purpose: str,
        now: datetime,
        *,
        cue_event_id: str | None = None,
    ) -> BoundMemory:
        Repository.lock_stream(connection, scope.character_id)
        grant = _require_scope(connection, scope, "character.read")
        # 来信与引用事实分别绑定。即使事实仍有效，来信撤回后也应停止发送这条回复。
        cue = (
            CueReference(cue_event_id, self._register_source(connection, scope, cue_event_id))
            if cue_event_id is not None
            else None
        )
        binding = BoundMemory(scope, grant["scope_revision"], purpose, records, cue)
        if not MemoryStore.validate_refs(connection, binding, now, purpose=purpose):
            raise ApplicationError(409, "memory_source_revoked")
        return binding

    @staticmethod
    def validate_refs(
        connection: Connection, binding: BoundMemory, now: datetime, *, purpose: str
    ) -> bool:
        if not purpose or purpose != binding.purpose or len(binding.records) > 8:
            return False
        Repository.lock_stream(connection, binding.scope.character_id)
        try:
            grant = _require_scope(connection, binding.scope, "character.read")
        except ApplicationError:
            return False
        if grant["scope_revision"] != binding.scope_revision:
            return False
        if binding.cue is not None:
            current_cue = connection.execute(
                text("""
                SELECT s.source_revision FROM memory_sources s JOIN events e USING (character_id, event_id)
                WHERE e.character_id = :character AND e.channel_id = :channel
                  AND e.conversation_id = :conversation AND e.event_id = :event
                  AND e.type = 'message.received' AND e.data->>'kind' IN ('created', 'edited')
                  AND s.deleted_at IS NULL AND s.raw_pruned_at IS NULL
                  AND (s.raw_expires_at IS NULL OR s.raw_expires_at > :now)
                """),
                {**_scope_params(binding.scope), "event": binding.cue.event_id, "now": now},
            ).scalar_one_or_none()
            if current_cue != binding.cue.revision:
                return False
        if not binding.records:
            return True
        found = MemoryStore._visible(
            connection,
            binding.scope,
            now,
            None,
            None,
            None,
            8,
            references=tuple(ref.record_id for ref in binding.records),
        )
        return {item.reference for item in found} == set(binding.records)

    def delete_source(
        self, connection: Connection, scope: MemoryScope, event_id: str, now: datetime
    ) -> bool:
        Repository.lock_stream(connection, scope.character_id)
        _require_scope(connection, scope, "character.control")
        deleted = (
            connection.execute(
                text("""
            SELECT s.deleted_at
            FROM events e LEFT JOIN memory_sources s USING (character_id, event_id)
            WHERE e.character_id = :character AND e.event_id = :event
              AND e.channel_id = :channel AND e.conversation_id = :conversation
        """),
                {**_scope_params(scope), "event": event_id},
            )
            .mappings()
            .one_or_none()
        )
        if deleted is None:
            raise ApplicationError(404, "memory_source_not_found")
        if deleted["deleted_at"] is not None:
            return False
        self._register_source(connection, scope, event_id)
        self.invalidate_source(connection, scope.character_id, event_id, now)
        return True

    @staticmethod
    def invalidate_source(
        connection: Connection, character_id: str, event_id: str, now: datetime
    ) -> None:
        """Invalidate a source previously matched to an authorized conversation."""
        connection.execute(
            text("""
            INSERT INTO memory_sources (event_id, character_id)
            VALUES (:event, :character) ON CONFLICT (event_id) DO NOTHING
        """),
            {"event": event_id, "character": character_id},
        )
        _redact_raw(connection, character_id, event_id)
        connection.execute(
            text("""
            UPDATE memory_sources SET deleted_at = :now, raw_pruned_at = COALESCE(raw_pruned_at, :now),
                source_revision = source_revision + 1
            WHERE event_id = :event AND deleted_at IS NULL
        """),
            {"now": now, "event": event_id},
        )
        connection.execute(
            text("""
            UPDATE memory_records SET deleted_at = :now, summary = NULL,
                next_step = NULL, project_label = NULL, memory_value = NULL
            WHERE deleted_at IS NULL AND record_id IN (
                SELECT record_id FROM memory_evidence WHERE event_id = :event
            )
        """),
            {"now": now, "event": event_id},
        )

    def expire_originals(self, connection: Connection, character_id: str, now: datetime) -> int:
        Repository.lock_stream(connection, character_id)
        entries = (
            connection.execute(
                text("""
            UPDATE memory_sources SET raw_pruned_at = :now
            WHERE character_id = :character AND raw_pruned_at IS NULL AND raw_expires_at <= :now
            RETURNING event_id
        """),
                {"character": character_id, "now": now},
            )
            .scalars()
            .all()
        )
        for event_id in entries:
            _redact_raw(connection, character_id, event_id)
        return len(entries)

    def consolidate_inbox(self, connection: Connection, character_id: str, now: datetime) -> int:
        """为普通会话建立轻量情节索引，并登记原文留存期限。"""
        Repository.lock_stream(connection, character_id)
        pending = (
            connection.execute(
                text("""
            SELECT e.event_id, e.channel_id, e.conversation_id
            FROM events e LEFT JOIN memory_sources s USING (character_id, event_id)
            WHERE e.character_id = :character AND e.type = 'message.received'
              AND e.channel_id IS NOT NULL AND s.event_id IS NULL
              AND e.data->>'kind' IS DISTINCT FROM 'deleted'
            ORDER BY e.sequence LIMIT 8
        """),
                {"character": character_id},
            )
            .mappings()
            .all()
        )
        for row in pending:
            scope = MemoryScope(character_id, "runtime", row["channel_id"], row["conversation_id"])
            draft = MemoryDraft((row["event_id"],), "该会话有一次已记录的消息来往。")
            self._insert(connection, scope, draft, now, fingerprint=_fingerprint(draft))
        return len(pending)
