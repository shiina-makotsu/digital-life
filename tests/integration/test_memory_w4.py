from dataclasses import replace
from datetime import timedelta

import pytest
from sqlalchemy import text

from digital_life.adapters.storage.repository import Repository, utc_text
from digital_life.cognition.runtime import advance_cognition
from digital_life.config import (
    FIXTURE_CHANNEL,
    FIXTURE_CHARACTER,
    FIXTURE_GROUP,
    FIXTURE_PRIVATE,
    SYNTHETIC_ANCHOR,
)
from digital_life.errors import ApplicationError
from digital_life.memory.recall import is_resume_cue, recall_project
from digital_life.memory.store import MemoryStore
from digital_life.memory.types import MemoryCue, MemoryDraft, MemoryReference, MemoryScope
from digital_life.runtime.store import RuntimeTransaction

WHEN = SYNTHETIC_ANCHOR
OWNER = MemoryScope(FIXTURE_CHARACTER, "fixture-owner", FIXTURE_CHANNEL, FIXTURE_GROUP)
READER = replace(OWNER, subject_id="fixture-reader")


def record_event(engine, source_id, when=WHEN, conversation=FIXTURE_GROUP):
    payload = {
        "channel_id": FIXTURE_CHANNEL,
        "conversation_id": conversation,
        "source_event_id": source_id,
        "kind": "created",
        "platform_message_id": source_id,
        "sender_id": "fixture-only",
        "occurred_at": utc_text(when),
        "content": {"text": f"合成原文 {source_id}", "media_refs": []},
    }
    event_id, duplicate = Repository(engine).record_inbound(
        FIXTURE_CHARACTER, "fixture-channel", payload, when
    )
    assert not duplicate
    return event_id, payload


def make_fact(event, **changes):
    return replace(
        MemoryDraft(
            (event,),
            "颜色用蓝",
            kind="fact",
            evidence_kind="confirmed",
            project_id="alpha",
            project_label="同名稿件",
            project_version=1,
            fact_key="appearance",
            next_step="核对工作台记录",
        ),
        **changes,
    )


def test_t04_correction_preserves_history_and_invalidates_bound_draft(database):
    _, engine, _, _ = database
    event, _ = record_event(engine, "old")
    correction_at = WHEN + timedelta(minutes=1)
    correction_event, _ = record_event(engine, "new", correction_at)
    store = MemoryStore()
    with engine.begin() as connection:
        first = store.remember(connection, OWNER, make_fact(event), WHEN)
        assert store.remember(connection, OWNER, make_fact(event), WHEN) == first
        old_binding = store.bind(connection, OWNER, (first,), "delivery", WHEN)
        newest = make_fact(correction_event, summary="颜色改成红")
        updated = store.correct(connection, OWNER, first, newest, correction_at)
        assert updated.revision == first.revision + 1
        assert store.correct(connection, OWNER, first, newest, correction_at) == updated
        proposed = replace(newest, evidence_kind="hypothesis")
        with pytest.raises(ApplicationError):
            store.correct(connection, OWNER, updated, proposed, correction_at)
        assert [fact.summary for fact in store.visible(connection, READER, correction_at)] == [
            "颜色改成红"
        ]
        assert [
            fact.summary for fact in store.visible(connection, READER, correction_at, as_of=WHEN)
        ] == ["颜色用蓝"]
        assert not store.validate_refs(connection, old_binding, correction_at, purpose="delivery")
        binding = store.bind(connection, OWNER, (updated,), "delivery", correction_at)
        assert store.validate_refs(connection, binding, correction_at, purpose="delivery")
        assert not store.validate_refs(connection, binding, correction_at, purpose="other")
        assert store.delete_source(connection, OWNER, correction_event, correction_at)
        assert not store.delete_source(connection, OWNER, correction_event, correction_at)
        assert not store.visible(connection, OWNER, correction_at)
        assert not store.validate_refs(connection, binding, correction_at, purpose="delivery")


def test_t05_scope_and_version_are_checked_before_project_resolution(database):
    _, engine, _, _ = database
    first_event, _ = record_event(engine, "group-alpha")
    second_event, _ = record_event(engine, "group-beta")
    hidden_event, _ = record_event(engine, "other-room", conversation=FIXTURE_PRIVATE)
    private_scope = replace(OWNER, conversation_id=FIXTURE_PRIVATE)
    store = MemoryStore()
    assert is_resume_cue("上次说的呢") and is_resume_cue("昨天那个…")
    assert is_resume_cue("继续同名稿件v2")
    assert not is_resume_cue("昨天吃了泡面") and not is_resume_cue("刚才下载了 v2")
    with engine.begin() as connection:
        first = store.remember(connection, OWNER, make_fact(first_event), WHEN)
        store.remember(
            connection, OWNER, make_fact(second_event, project_id="beta", project_version=2), WHEN
        )
        store.remember(
            connection, private_scope, make_fact(hidden_event, project_id="hidden"), WHEN
        )
        ambiguous = recall_project(connection, READER, MemoryCue("接着做同名稿件"), WHEN)
        assert ambiguous.action == "clarify"
        assert {item.project_id for item in ambiguous.records} == {"alpha", "beta"}
        selected = recall_project(
            connection,
            READER,
            MemoryCue("继续写", project_id="alpha", project_version=1),
            WHEN,
        )
        assert selected.action == "inspect_project" and selected.records[0].reference == first
        with pytest.raises(ApplicationError) as denied:
            recall_project(
                connection,
                replace(READER, conversation_id=FIXTURE_PRIVATE),
                MemoryCue("继续"),
                WHEN,
            )
        assert denied.value.status == 404
        binding = store.bind(connection, READER, (first,), "delivery", WHEN)
        connection.execute(
            text("""
            UPDATE actor_grants SET scope_revision = scope_revision + 1
            WHERE character_id = :character AND subject_id = :subject
        """),
            {"character": OWNER.character_id, "subject": READER.subject_id},
        )
        assert not store.validate_refs(connection, binding, WHEN, purpose="delivery")


def test_short_original_retention_keeps_provenance_and_idempotency(database):
    _, engine, _, _ = database
    event, payload = record_event(engine, "retention")
    store = MemoryStore(raw_retention=timedelta(minutes=1))
    expiry = WHEN + timedelta(minutes=1)
    with engine.begin() as connection:
        fact = store.remember(connection, OWNER, make_fact(event), WHEN)
        assert store.expire_originals(connection, OWNER.character_id, WHEN) == 0
        assert store.expire_originals(connection, OWNER.character_id, expiry) == 1
        assert store.expire_originals(connection, OWNER.character_id, expiry) == 0
        retained = store.visible(connection, OWNER, expiry)
        assert retained[0].sources == (event,) and retained[0].reference == fact
        assert (
            connection.execute(
                text("SELECT data FROM events WHERE event_id = :event"), {"event": event}
            ).scalar_one()["raw_available"]
            is False
        )
        assert (
            connection.execute(
                text("SELECT payload FROM inbox WHERE event_id = :event"), {"event": event}
            ).scalar_one()
            == {}
        )
    assert Repository(engine).record_inbound(
        OWNER.character_id, "fixture-channel", payload, expiry
    ) == (event, True)


def test_cognition_tick_is_bounded_and_idempotent(database):
    _, engine, _, _ = database
    event, _ = record_event(engine, "unassigned")
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, OWNER.character_id, WHEN)
        first = advance_cognition(tx)
        assert first.action.kind == "wait"
        assert advance_cognition(tx) is None
        store = MemoryStore()
        summary = store.visible(connection, OWNER, WHEN)
        assert summary[0].sources == (event,)
        assert "合成原文" not in summary[0].summary
        records = connection.execute(text("SELECT COUNT(*) FROM cognition_decisions")).scalar_one()
        assert records == 1
        with pytest.raises(ApplicationError):
            store.bind(
                connection,
                OWNER,
                (MemoryReference(summary[0].reference.record_id, 8),),
                "delivery",
                WHEN,
            )
