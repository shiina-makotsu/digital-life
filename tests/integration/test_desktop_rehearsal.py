from dataclasses import replace
from datetime import timedelta

from conftest import START, fixture_header, start_http

from digital_life.config import (
    FIXTURE_CHANNEL,
    FIXTURE_CHARACTER,
    FIXTURE_DESKTOP,
    FIXTURE_DESKTOP_PRIVATE,
    FIXTURE_GROUP,
)
from digital_life.entrypoints.seed import seed_fixture
from digital_life.runtime.life import advance_life
from digital_life.runtime.store import RuntimeTransaction
from digital_life.runtime.worker import RuntimeWorker
from digital_life.world.room import Room


def test_desktop_rehearsal_scopes_inbox_and_emits_a_real_receipt(database):
    _, engine, _, baseline = database
    token = "d" * 32
    auth = {"Authorization": f"Bearer {token}"}
    settings = replace(
        baseline,
        runtime_enabled=True,
        integrations_enabled=True,
        tokens=(*baseline.tokens, ("fixture-desktop", token.encode())),
    )
    character = f"/v1/characters/{FIXTURE_CHARACTER}"
    inbox = character + "/messages/inbound"
    deliveries = character + "/deliveries"
    message = {
        "channel_id": FIXTURE_DESKTOP,
        "conversation_id": FIXTURE_DESKTOP_PRIVATE,
        "source_event_id": "rehearsal-message",
        "platform_message_id": "rehearsal-message",
        "sender_id": "sim-desktop-visitor",
        "kind": "created",
        "occurred_at": START.isoformat(),
        "content": {"text": "合成桌面消息", "media_refs": []},
    }
    with start_http(settings, launch_worker=lambda _: None) as client:
        assert client.post(inbox, headers=auth, json=message).status_code == 404
        with engine.begin() as connection:
            seed_fixture(connection, integrations=True, desktop_chat=True)
        assert client.post(inbox, headers=fixture_header(1), json=message).status_code == 403
        assert client.get(character + "/state", headers=auth).status_code == 403
        other_chat = {**message, "channel_id": FIXTURE_CHANNEL, "conversation_id": FIXTURE_GROUP}
        assert client.post(inbox, headers=auth, json=other_chat).status_code == 404
        first = client.post(inbox, headers=auth, json=message)
        assert first.status_code == 202
        assert client.post(inbox, headers=auth, json=message).json() == {
            "event_id": first.json()["event_id"],
            "duplicate": True,
        }
        claim = {"channel_id": FIXTURE_DESKTOP, "limit": 1}
        assert client.post(deliveries + "/claim", headers=auth, json=claim).json() == {
            "deliveries": []
        }
        worker = RuntimeWorker(
            engine,
            FIXTURE_CHARACTER,
            lease_time=timedelta(seconds=8),
            advance=lambda tx: advance_life(tx, simulated_social=True),
        )
        lease = worker.acquire(START)
        assert lease
        with engine.begin() as connection:
            room = Room.load(RuntimeTransaction(connection, FIXTURE_CHARACTER, START))
            room.project["checkpoints"] = [{"day": START.date().isoformat()} for _ in range(3)]
            room.save()
        assert (
            client.post(
                character + "/commands",
                headers={**fixture_header(0), "Idempotency-Key": "desktop-wake"},
                json={"type": "wake", "args": {}},
            ).status_code
            == 202
        )
        assert worker.tick(lease, START)

        result = client.post(deliveries + "/claim", headers=auth, json=claim)
        assert result.status_code == 200
        (item,) = result.json()["deliveries"]
        assert item["conversation_id"] == FIXTURE_DESKTOP_PRIVATE
        assert "手头这件做完" in item["content"]["text"]
        path = deliveries + "/" + item["delivery_id"]
        assert (
            client.post(
                path + "/begin", headers=auth, json={"lease_id": item["lease_id"]}
            ).status_code
            == 200
        )
        receipt = {
            "lease_id": item["lease_id"],
            "receipt_id": "rehearsal-rendered",
            "status": "delivered",
            "platform_message_id": item["delivery_id"],
            "occurred_at": START.isoformat(),
        }
        assert (
            client.post(path + "/receipts", headers=auth, json=receipt).json()["status"]
            == "delivered"
        )
        assert client.post(path + "/receipts", headers=auth, json=receipt).json()["duplicate"]
        assert client.post(deliveries + "/claim", headers=auth, json=claim).json() == {
            "deliveries": []
        }


def test_desktop_snack_changes_the_shared_body_only_for_the_local_conversation(database):
    _, engine, _, baseline = database
    token = "d" * 32
    auth = {"Authorization": f"Bearer {token}"}
    settings = replace(
        baseline,
        life_enabled=True,
        runtime_enabled=True,
        integrations_enabled=True,
        tokens=(*baseline.tokens, ("fixture-desktop", token.encode())),
    )
    with engine.begin() as connection:
        seed_fixture(connection, integrations=True, desktop_chat=True, default_desktop_pet=True)
        tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, START)
        tx.set_runtime_status("running")
        tx.sleep("awake")
        room = Room.load(tx)
        room.body["hunger"] = 20
        room.save()
    root = f"/v1/characters/{FIXTURE_CHARACTER}"
    snack = root + "/life/desktop-snack"
    with start_http(settings, launch_worker=lambda _: None) as client:
        clock = root + "/life/desktop-clock"
        body = {"timezone": "America/Los_Angeles"}
        assert client.post(clock, headers=fixture_header(2), json=body).status_code == 403
        assert (
            client.post(clock, headers=auth, json={"timezone": "No/Such_Zone"}).status_code == 422
        )
        assert client.post(clock, headers=auth, json=body).json() == body
        assert (
            client.get(root + "/state", headers=fixture_header(0)).json()["world_timezone"]
            == body["timezone"]
        )
        assert client.post(snack, headers=fixture_header(2)).status_code == 403
        assert client.post(snack, headers=auth).json() == {"accepted": True, "hunger": 4}
        with engine.begin() as connection:
            tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, START)
            assert Room.load(tx).body["hunger"] == 4
            tx.sleep("sleeping")
        assert client.post(snack, headers=auth).status_code == 409
        with engine.begin() as connection:
            tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, START)
            assert Room.load(tx).body["hunger"] == 4
