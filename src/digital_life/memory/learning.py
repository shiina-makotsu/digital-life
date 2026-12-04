"""在现有的记忆维护事务内形成对话记忆，保留归档、来源与修订。"""

import json
from datetime import timedelta

from sqlalchemy import text

from digital_life.adapters.storage.repository import Repository
from digital_life.config import FIXTURE_OWNER
from digital_life.memory.language import (
    MAX_LEARNING_CHARS,
    extract_memory,
    stable_key,
)
from digital_life.memory.store import MemoryStore, _fingerprint, _scope_params, _validate_draft
from digital_life.memory.types import MemoryDraft, MemoryReference, MemoryScope

LEARNER_VERSION = "chat-learning-v1"


def learned_params(scope, person, category, key):
    return {**_scope_params(scope), "person": person, "category": category, "key": key}


def retire_learning(connection, scope, person, category, key, now):
    connection.execute(
        text("""
        UPDATE memory_records SET valid_until=GREATEST(valid_from,:now)
        WHERE character_id=:character AND channel_id=:channel AND conversation_id=:conversation
          AND person_id=:person AND category=:category AND fact_key=:key
          AND valid_until IS NULL AND deleted_at IS NULL
    """),
        {**learned_params(scope, person, category, key), "now": now},
    )


def source_ids(connection, record_id):
    return tuple(
        connection.execute(
            text("""
        SELECT m.event_id FROM memory_evidence m JOIN events e USING (event_id)
        WHERE m.record_id=:record ORDER BY e.sequence
    """),
            {"record": record_id},
        ).scalars()
    )


def save_learned(connection, scope, draft, now):
    _validate_draft(draft)
    latest = (
        connection.execute(
            text("""
        SELECT * FROM memory_records
        WHERE character_id=:character AND channel_id=:channel AND conversation_id=:conversation
          AND person_id=:person AND category=:category AND fact_key=:key
          AND (CAST(:project AS text) IS NULL OR project_id=:project)
          AND (CAST(:version AS bigint) IS NULL OR project_version=:version)
        ORDER BY revision DESC LIMIT 1
    """),
            {
                **learned_params(scope, draft.person_id, draft.category, draft.fact_key),
                "project": draft.project_id,
                "version": draft.project_version,
            },
        )
        .mappings()
        .one_or_none()
    )
    if latest:
        previous_sources = source_ids(connection, latest["record_id"])
        if latest["discarded"] and set(draft.sources) <= set(previous_sources):
            # 所有者排除后，相同证据集不能在下一个维护周期中再次写入。
            return None
        if (
            draft.category != "behavior"
            and draft.evidence_at
            and latest["evidence_at"]
            and draft.evidence_at < latest["evidence_at"]
        ):
            return None
        if latest["valid_until"] is None and latest["deleted_at"] is None:
            relevant_fields = (
                "plan_state",
                "resume_at",
                "effective_until",
                "memory_value",
                "next_step",
            )
            if set(draft.sources) == set(previous_sources) and all(
                latest[key] == getattr(draft, key) for key in relevant_fields
            ):
                return MemoryReference(latest["record_id"], latest["revision"])
            connection.execute(
                text("""
                UPDATE memory_records SET valid_until=GREATEST(valid_from,:now)
                WHERE record_id=:id
            """),
                {"now": now, "id": latest["record_id"]},
            )
    parent = latest["record_id"] if latest else None
    return MemoryStore()._insert(
        connection,
        scope,
        draft,
        now,
        fingerprint=_fingerprint(draft, parent),
        revision=latest["revision"] + 1 if latest else 1,
        supersedes_id=parent,
    )


def _contextual_project(connection, scope, person, row):
    fields = {
        **_scope_params(scope),
        "person": person,
        "sequence": row["sequence"],
        "since": row["occurred_at"] - timedelta(days=2),
        "at": row["occurred_at"],
    }
    anchors = (
        connection.execute(
            text("""
        SELECT DISTINCT ON (m.learning_anchor->>'label', m.learning_anchor->>'version')
               m.learning_anchor FROM memory_sources m JOIN events e USING (event_id)
        JOIN inbox i USING (event_id)
        WHERE e.character_id=:character AND e.channel_id=:channel AND e.conversation_id=:conversation
          AND i.payload->>'sender_id'=:person AND e.sequence < :sequence
          AND e.occurred_at BETWEEN :since AND :at
          AND m.learning_anchor IS NOT NULL AND m.deleted_at IS NULL AND m.raw_pruned_at IS NULL
        ORDER BY m.learning_anchor->>'label',m.learning_anchor->>'version',e.sequence DESC LIMIT 2
    """),
            fields,
        )
        .scalars()
        .all()
    )
    rows = (
        connection.execute(
            text("""
        SELECT record_id, project_label AS label, project_version AS version, next_step, plan_state
        FROM memory_records
        WHERE character_id=:character AND channel_id=:channel AND conversation_id=:conversation
          AND person_id=:person AND category='project' AND valid_until IS NULL AND deleted_at IS NULL
          AND evidence_at <= :at
        ORDER BY evidence_at DESC LIMIT 2
    """),
            fields,
        )
        .mappings()
        .all()
    )
    if len(anchors) == 1:
        anchor = anchors[0]
        matching = [
            row
            for row in rows
            if (row["label"], row["version"]) == (anchor["label"], anchor["version"])
        ]
        return dict(matching[0]) if len(matching) == 1 else anchor
    return dict(rows[0]) if not anchors and len(rows) == 1 else None


def _project_draft(connection, person, row, intent, context):
    label = intent.label or (context and context["label"])
    version = intent.version or (context and context["version"])
    if not label or not version:
        return None
    state = intent.state
    step = intent.value
    sources = [row["event_id"]]
    if context and "record_id" in context:
        sources = [*source_ids(connection, context["record_id"])[-7:], *sources]
        step = step or context["next_step"]
    elif context and "anchor_source" in context:
        sources.insert(0, context["anchor_source"])
    if not step:
        return None
    return MemoryDraft(
        tuple(sources),
        f"已记录「{label}」第 {version} 版的项目安排",
        kind="fact",
        evidence_kind="confirmed",
        next_step=step,
        project_id="learned-" + stable_key(person + "\n" + label),
        project_label=label,
        project_version=version,
        fact_key="next-step",
        summarizer_version=LEARNER_VERSION,
        person_id=person,
        category="project",
        plan_state=state,
        resume_at=intent.resume_at,
        evidence_at=row["occurred_at"],
    )


def _learn(connection, scope, person, row, intent, now):
    if intent.kind == "preference":
        draft = MemoryDraft(
            (row["event_id"],),
            ("明确表示不再偏好" if intent.state == "cancelled" else "明确表达的偏好")
            + "："
            + intent.value,
            kind="fact",
            evidence_kind="confirmed",
            fact_key=intent.key,
            person_id=person,
            category="preference",
            memory_value=intent.note or intent.value,
            plan_state=intent.state,
            evidence_at=row["occurred_at"],
            summarizer_version=LEARNER_VERSION,
        )
        recorded = save_learned(connection, scope, draft, now)
        if recorded:
            retire_learning(connection, scope, person, "behavior", intent.key, now)
        return recorded
    context = (
        None if intent.kind == "project" else _contextual_project(connection, scope, person, row)
    )
    draft = _project_draft(connection, person, row, intent, context)
    return save_learned(connection, scope, draft, now) if draft else None


def learn_conversations(connection, store, character_id, now):
    Repository.lock_stream(connection, character_id)
    zone = Repository.get_state(connection, character_id)["world_timezone"]
    rows = (
        connection.execute(
            text("""
        SELECT e.event_id,e.channel_id,e.conversation_id,e.sequence,e.occurred_at,
               i.payload->>'sender_id' AS person_id,
               LEFT(i.payload #>> '{content,text}', :limit) AS phrase,
               EXISTS (
                 SELECT 1 FROM actor_grants g WHERE g.character_id=e.character_id AND g.channel_id=e.channel_id
                   AND e.conversation_id=ANY(g.conversation_ids) AND 'channel.inbound'=ANY(g.capabilities)
               ) AS allowed
        FROM events e JOIN inbox i USING (event_id)
        LEFT JOIN memory_sources s ON s.event_id=e.event_id
        WHERE e.character_id=:character AND e.type='message.received'
          AND e.recorded_at>:since AND e.recorded_at<=:now
          AND e.data->>'kind' IN ('created','edited')
          AND s.learning_status IS NULL AND s.deleted_at IS NULL AND s.raw_pruned_at IS NULL
        ORDER BY e.sequence LIMIT 8
    """),
            {
                "character": character_id,
                "limit": MAX_LEARNING_CHARS + 1,
                "now": now,
                "since": now - store.raw_retention,
            },
        )
        .mappings()
        .all()
    )
    learned = 0
    for row in rows:
        scope = MemoryScope(character_id, FIXTURE_OWNER, row["channel_id"], row["conversation_id"])
        store._register_source(connection, scope, row["event_id"])
        status, note, anchor = "ignored", None, None
        person = row["person_id"]
        if (
            row["allowed"]
            and person
            and len(person) <= 160
            and not person.startswith("telegram:sender-chat:")
        ):
            intent = extract_memory(row["phrase"] or "", row["occurred_at"], zone)
            if intent and intent.kind in ("candidate", "anchor"):
                status, note = "candidate", intent.note
                if intent.kind == "anchor":
                    anchor = {
                        "label": intent.label,
                        "version": intent.version,
                        "anchor_source": row["event_id"],
                    }
            elif intent:
                reference = _learn(connection, scope, person, row, intent, now)
                status, note = (
                    ("learned", None)
                    if reference
                    else ("candidate", "需要确认要更新的项目或适用范围")
                )
        connection.execute(
            text("""
            UPDATE memory_sources SET learning_status=:status, learning_note=:note,
                learning_anchor=CAST(:anchor AS jsonb) WHERE event_id=:event
        """),
            {
                "status": status,
                "note": note,
                "anchor": json.dumps(anchor) if anchor else None,
                "event": row["event_id"],
            },
        )
        learned += status != "ignored"
    return learned
