from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from threading import Barrier

import pytest
from conftest import START, fixture_header, start_http
from sqlalchemy import text

from digital_life.adapters.storage.outbox import DISPATCH_DURATION, Outbox
from digital_life.adapters.storage.repository import utc_text
from digital_life.config import FIXTURE_CHANNEL, FIXTURE_CHARACTER, FIXTURE_GROUP, FIXTURE_PRIVATE
from digital_life.contracts import accepts_schema
from digital_life.cursors import CursorCodec
from digital_life.errors import ApplicationError
from digital_life.runtime.store import RuntimeTransaction

CHARACTER = FIXTURE_CHARACTER
CHANNEL = FIXTURE_CHANNEL
OWNER = "fixture-owner"
READER = "fixture-reader"
SENDER = "fixture-channel"


@pytest.fixture
def delivery_system(database):
    _, engine, _, settings = database
    with engine.begin() as connection:
        connection.execute(
            text("""
            UPDATE characters SET runtime_status = 'running', runtime_epoch = 1,
                runtime_owner = 'outbox-tests', runtime_lease_until = :until,
                sleep_phase = 'awake', sleep_cause = NULL, sleep_since = NULL, sleep_cycle = NULL
            WHERE character_id = :character
        """),
            {"character": CHARACTER, "until": START + timedelta(hours=2)},
        )
        connection.execute(
            text("""
            UPDATE actor_grants SET capabilities = array_append(capabilities, 'channel.outbound')
            WHERE character_id = :character AND subject_id = :subject
              AND NOT 'channel.outbound' = ANY(capabilities)
        """),
            {"character": CHARACTER, "subject": SENDER},
        )
    return engine, settings, Outbox(engine, CursorCodec(settings.cursor_key))


def enqueue(delivery_system, key: str, conversation: str = FIXTURE_GROUP) -> dict:
    engine, _, outbox = delivery_system
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, CHARACTER, START)
        return outbox.enqueue(
            tx,
            channel_id=CHANNEL,
            conversation_id=conversation,
            idempotency_key=key,
            content={"text": f"synthetic-{key}", "media_refs": []},
            expires_at=START + timedelta(hours=1),
        )


def post_receipt(
    outbox: Outbox, lease: dict, receipt_id: str, status: str, platform_id=None
) -> dict:
    payload = {
        "lease_id": lease["lease_id"],
        "receipt_id": receipt_id,
        "status": status,
        "occurred_at": utc_text(START + timedelta(seconds=1)),
    }
    if platform_id:
        payload["platform_message_id"] = platform_id
    return outbox.receipt(CHARACTER, SENDER, lease["delivery_id"], payload, START)


def test_begin_and_revoke_have_one_winner(delivery_system):
    _, _, outbox = delivery_system
    delivery = enqueue(delivery_system, "race")
    lease = outbox.claim(CHARACTER, SENDER, CHANNEL, 1, START)["deliveries"][0]
    assert enqueue(delivery_system, "race")["status"] == "leased"
    assert accepts_schema("Delivery", lease)
    barrier = Barrier(2)

    def attempt(call, *args):
        barrier.wait(timeout=3)
        try:
            return call(*args)
        except ApplicationError as error:
            return error

    delivery_id = delivery["delivery_id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        begin = pool.submit(
            attempt, outbox.begin, CHARACTER, SENDER, delivery_id, lease["lease_id"], START
        )
        revoke = pool.submit(attempt, outbox.revoke, CHARACTER, OWNER, delivery_id, START)
        results = [begin.result(timeout=6), revoke.result(timeout=6)]
    winners = [result for result in results if isinstance(result, dict)]
    losers = [result for result in results if isinstance(result, ApplicationError)]
    assert len(winners) == len(losers) == 1
    assert losers[0].status == 409
    assert outbox.detail(CHARACTER, OWNER, delivery_id)["status"] == winners[0]["status"]
    with pytest.raises(ApplicationError, match="lease_conflict"):
        outbox.begin(CHARACTER, SENDER, delivery_id, lease["lease_id"], START)
    if winners[0]["status"] == "revoked":
        assert outbox.revoke(CHARACTER, OWNER, delivery_id, START) == winners[0]


def test_receipt_identity_and_positive_evidence_are_monotonic(delivery_system):
    _, _, outbox = delivery_system
    enqueue(delivery_system, "first")
    enqueue(delivery_system, "second")
    first, second = outbox.claim(CHARACTER, SENDER, CHANNEL, 2, START)["deliveries"]
    for lease in (first, second):
        outbox.begin(CHARACTER, SENDER, lease["delivery_id"], lease["lease_id"], START)
    unknown = post_receipt(outbox, first, "same-platform-receipt", "unknown")
    assert unknown["status"] == "unknown" and unknown["reconciliation_status"] == "pending"
    assert post_receipt(outbox, first, "same-platform-receipt", "unknown") == {
        **unknown,
        "duplicate": True,
    }
    assert post_receipt(outbox, second, "same-platform-receipt", "unknown")["duplicate"] is False
    with pytest.raises(ApplicationError, match="idempotency_conflict"):
        post_receipt(outbox, first, "same-platform-receipt", "failed")
    accepted = post_receipt(outbox, first, "platform-accepted", "submitted", "posted-1")
    assert accepted["status"] == "submitted" and accepted["reconciliation_status"] == "pending"
    assert post_receipt(outbox, first, "late-failure", "failed")["status"] == "submitted"
    delivered = post_receipt(outbox, first, "platform-delivery", "delivered", "posted-1")
    assert delivered["status"] == "delivered" and delivered["reconciliation_status"] == "none"
    assert post_receipt(outbox, first, "another-late-failure", "failed")["status"] == "delivered"
    assert accepts_schema("ReceiptResult", delivered)


def test_reconciliation_needs_proof_and_retries_same_intent(delivery_system):
    engine, _, outbox = delivery_system
    delivery = enqueue(delivery_system, "review")
    delivery_id = delivery["delivery_id"]
    lease = outbox.claim(CHARACTER, SENDER, CHANNEL, 1, START)["deliveries"][0]
    deadline = datetime_with_deadline(outbox, lease)
    missing_receipt_at = deadline + timedelta(seconds=1)
    with engine.begin() as connection:
        outbox.advance(
            RuntimeTransaction(connection, CHARACTER, missing_receipt_at), missing_receipt_at
        )
    unknown = outbox.detail(CHARACTER, OWNER, delivery_id)
    payload = {
        "action": "confirm_not_dispatched",
        "evidence_ref": "arbitrary-admin-assertion",
        "expected_delivery_revision": unknown["delivery_revision"],
    }
    with pytest.raises(ApplicationError, match="delivery_evidence_unverified"):
        outbox.reconcile(CHARACTER, OWNER, delivery_id, "proof", payload, missing_receipt_at)
    with engine.begin() as connection:
        proof = outbox.record_verified_nondispatch(
            RuntimeTransaction(connection, CHARACTER, missing_receipt_at),
            delivery_id=delivery_id,
            lease_id=lease["lease_id"],
            kind="local_preflight_rejection",
            provenance="synthetic verifier: transport was never entered",
        )
    assert outbox.detail(CHARACTER, OWNER, delivery_id)["verified_evidence_refs"] == [proof]
    assert "verified_evidence_refs" not in outbox.detail(CHARACTER, READER, delivery_id)
    payload["evidence_ref"] = proof
    requeued = outbox.reconcile(CHARACTER, OWNER, delivery_id, "proof", payload, missing_receipt_at)
    assert requeued["status"] == "queued" and requeued["reconciliation_status"] == "none"
    assert (
        outbox.reconcile(CHARACTER, OWNER, delivery_id, "proof", payload, missing_receipt_at)
        == requeued
    )
    with pytest.raises(ApplicationError, match="idempotency_key_conflict"):
        outbox.reconcile(
            CHARACTER,
            OWNER,
            delivery_id,
            "proof",
            {**payload, "evidence_ref": "other"},
            missing_receipt_at,
        )
    replacement = outbox.claim(CHARACTER, SENDER, CHANNEL, 1, missing_receipt_at)["deliveries"][0]
    assert (
        replacement["delivery_id"] == delivery_id
        and replacement["idempotency_key"] == lease["idempotency_key"]
    )
    assert replacement["lease_id"] != lease["lease_id"]
    assert post_receipt(outbox, lease, "old-unknown", "unknown")["status"] == "leased"
    assert (
        post_receipt(outbox, lease, "old-accepted", "submitted", "post-id")["status"] == "submitted"
    )
    with pytest.raises(ApplicationError, match="lease_conflict"):
        outbox.begin(CHARACTER, SENDER, delivery_id, replacement["lease_id"], missing_receipt_at)


def datetime_with_deadline(outbox, lease):
    from datetime import datetime

    permission = outbox.begin(CHARACTER, SENDER, lease["delivery_id"], lease["lease_id"], START)
    assert accepts_schema("DispatchPermission", permission)
    return datetime.fromisoformat(permission["dispatch_by_at"])


def test_lease_fence_and_private_projection(delivery_system):
    engine, _, outbox = delivery_system
    public = enqueue(delivery_system, "shared")
    secret = enqueue(delivery_system, "private", FIXTURE_PRIVATE)
    enqueue(delivery_system, "shared-next")
    original = outbox.claim(CHARACTER, SENDER, CHANNEL, 1, START)["deliveries"][0]
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, CHARACTER, START)
        tx.sleep("forced_sleep", "manual")
        tx.sleep("awake")
    with pytest.raises(ApplicationError, match="lease_conflict"):
        outbox.begin(CHARACTER, SENDER, public["delivery_id"], original["lease_id"], START)
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, CHARACTER, START)
        outbox.set_channel_enabled(tx, CHANNEL, False)
    assert outbox.claim(CHARACTER, SENDER, CHANNEL, 1, START)["deliveries"] == []
    with engine.begin() as connection:
        outbox.set_channel_enabled(RuntimeTransaction(connection, CHARACTER, START), CHANNEL, True)
    new = outbox.claim(CHARACTER, SENDER, CHANNEL, 1, START)["deliveries"][0]
    assert new["lease_id"] != original["lease_id"]
    with pytest.raises(ApplicationError, match="not_found"):
        outbox.detail(CHARACTER, READER, secret["delivery_id"])
    first = outbox.list(CHARACTER, READER, None, None, 1, START)
    assert first["has_more"] and first["deliveries"][0]["delivery_id"] == public["delivery_id"]
    assert accepts_schema("DeliveryPage", first)
    second = outbox.list(CHARACTER, READER, None, first["next_cursor"], 1, START)
    assert not second["has_more"] and secret["delivery_id"] not in str(second)
    for subject, state in ((OWNER, None), (READER, "pending")):
        with pytest.raises(ApplicationError, match="delivery_cursor_scope_changed"):
            outbox.list(CHARACTER, subject, state, first["next_cursor"], 1, START)
    with engine.begin() as connection:
        connection.execute(
            text("""
            UPDATE actor_grants SET scope_revision = scope_revision + 1
            WHERE character_id = :character AND subject_id = :reader
        """),
            {"character": CHARACTER, "reader": READER},
        )
    with pytest.raises(ApplicationError, match="delivery_cursor_scope_changed"):
        outbox.list(CHARACTER, READER, None, first["next_cursor"], 1, START)


def test_http_delivery_projection_and_exact_start_boundary(delivery_system):
    _, settings, _ = delivery_system
    secret = enqueue(delivery_system, "secret-http", FIXTURE_PRIVATE)
    shared = enqueue(delivery_system, "shared-http")
    prefix = f"/v1/characters/{CHARACTER}"
    with start_http(replace(settings, integrations_enabled=True)) as client:
        result = client.get(f"{prefix}/deliveries", headers=fixture_header(1))
        assert result.status_code == 200 and accepts_schema("DeliveryPage", result.json())
        assert {entry["delivery_id"] for entry in result.json()["deliveries"]} == {
            shared["delivery_id"]
        }
        assert (
            client.get(
                f"{prefix}/deliveries/{secret['delivery_id']}", headers=fixture_header(1)
            ).status_code
            == 404
        )
        acquired = client.post(
            f"{prefix}/deliveries/claim",
            headers=fixture_header(2),
            json={"channel_id": CHANNEL, "limit": 2},
        )
        assert acquired.status_code == 200 and accepts_schema("ClaimResult", acquired.json())
        lease = next(
            row
            for row in acquired.json()["deliveries"]
            if row["delivery_id"] == shared["delivery_id"]
        )
        begin = f"{prefix}/deliveries/{shared['delivery_id']}/begin"
        result = client.post(begin, headers=fixture_header(2), json={"lease_id": lease["lease_id"]})
        assert result.status_code == 200 and accepts_schema("DispatchPermission", result.json())
        assert result.json()["dispatch_by_at"] == utc_text(START + DISPATCH_DURATION)
        duplicate = client.post(
            begin, headers=fixture_header(2), json={"lease_id": lease["lease_id"]}
        )
        assert duplicate.status_code == 409 and duplicate.json()["code"] == "lease_conflict"
        events = client.get(f"{prefix}/events", headers=fixture_header(1)).json()["events"]
        assert events and all(accepts_schema("CharacterEvent", event) for event in events)
        assert all(event["data"]["delivery_id"] == shared["delivery_id"] for event in events)


def test_memory_source_is_rechecked_immediately_before_dispatch(delivery_system):
    from digital_life.adapters.storage.outbox import DRAFT_PURPOSE
    from digital_life.adapters.storage.repository import Repository
    from digital_life.memory.store import MemoryStore
    from digital_life.memory.types import MemoryDraft, MemoryScope

    engine, _, outbox = delivery_system
    scope = MemoryScope(CHARACTER, OWNER, CHANNEL, FIXTURE_GROUP)
    event_id, _ = Repository(engine).record_inbound(
        CHARACTER,
        SENDER,
        {
            "channel_id": CHANNEL,
            "conversation_id": FIXTURE_GROUP,
            "source_event_id": "test-bound-delivery-source",
            "platform_message_id": "synthetic-inbound",
            "kind": "created",
            "sender_id": "test-user",
            "occurred_at": utc_text(START),
            "content": {"text": "synthetic draft source", "media_refs": []},
        },
        START,
    )
    store = MemoryStore()
    with engine.begin() as connection:
        reference = store.remember(
            connection, scope, MemoryDraft((event_id,), "synthetic draft summary"), START
        )
        binding = store.bind(connection, scope, (reference,), DRAFT_PURPOSE, START)
        first, second = [
            outbox.enqueue(
                RuntimeTransaction(connection, CHARACTER, START),
                channel_id=CHANNEL,
                conversation_id=FIXTURE_GROUP,
                idempotency_key=f"draft-{index}",
                content={"text": "synthetic reply", "media_refs": []},
                expires_at=START + timedelta(minutes=1),
                memory_binding=binding,
            )
            for index in (1, 2)
        ]
    first_lease, second_lease = outbox.claim(CHARACTER, SENDER, CHANNEL, 2, START)["deliveries"]
    assert (
        outbox.begin(CHARACTER, SENDER, first["delivery_id"], first_lease["lease_id"], START)[
            "status"
        ]
        == "in_flight"
    )
    with engine.begin() as connection:
        store.delete_source(connection, scope, event_id, START + timedelta(seconds=1))
    with pytest.raises(ApplicationError, match="delivery_source_invalid"):
        outbox.begin(
            CHARACTER,
            SENDER,
            second["delivery_id"],
            second_lease["lease_id"],
            START + timedelta(seconds=2),
        )
    assert outbox.detail(CHARACTER, OWNER, first["delivery_id"])["status"] == "in_flight"
