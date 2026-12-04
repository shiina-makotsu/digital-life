import json
from dataclasses import replace
from datetime import timedelta

from conftest import START, fixture_header, start_http
from sqlalchemy import text

from digital_life.adapters.storage.outbox import Outbox
from digital_life.config import (
    FIXTURE_CHANNEL,
    FIXTURE_CHARACTER,
    FIXTURE_GROUP,
    FIXTURE_TELEGRAM,
    FIXTURE_TELEGRAM_GROUP,
)
from digital_life.entrypoints.seed import seed_fixture
from digital_life.runtime.store import RuntimeTransaction
from digital_life.runtime.worker import RuntimeWorker

C = f"/v1/characters/{FIXTURE_CHARACTER}"
OWNER = fixture_header(0)
READER = fixture_header(1)
ONEBOT = fixture_header(2)


def test_integrated_profile_links_observation_stream_and_dual_channels(database):
    _, engine, _, previous = database
    sensor_token = b"s" * 32
    telegram_token = b"t" * 32
    headers = {"Authorization": "Bearer " + sensor_token.decode()}
    telegram = {"Authorization": "Bearer " + telegram_token.decode()}
    settings = replace(
        previous,
        runtime_enabled=True,
        integrations_enabled=True,
        poll_seconds=0.03,
        tokens=(
            *previous.tokens,
            ("fixture-sensor", sensor_token),
            ("fixture-telegram", telegram_token),
        ),
    )
    with engine.begin() as connection:
        seed_fixture(connection, integrations=True)
        connection.execute(
            text("""
            UPDATE actor_grants SET capabilities = ARRAY['channel.inbound', 'channel.outbound']
            WHERE subject_id = 'fixture-channel'
        """)
        )
    worker = RuntimeWorker(engine, FIXTURE_CHARACTER, lease_time=timedelta(seconds=8))
    lease = worker.acquire(START)
    assert lease
    with start_http(settings, launch_worker=lambda _: None) as client:
        baseline = client.get(C + "/state", headers=OWNER).json()
        cursor = baseline["event_cursor"]
        observation = {
            "source_id": "fixture-sensor",
            "source_event_id": "screen-1",
            "observation_revision": 1,
            "kind": "structured",
            "occurred_at": START.isoformat(),
            "data": {"scene": "idle"},
        }
        endpoint = C + "/observations"
        new = client.post(endpoint, headers=headers, json=observation)
        assert new.status_code == 202
        assert client.post(endpoint, headers=headers, json=observation).json() == {
            "event_id": new.json()["event_id"],
            "duplicate": True,
        }
        stale = client.post(
            endpoint, headers=headers, json={**observation, "source_event_id": "screen-2"}
        )
        assert stale.status_code == 409
        visible = client.get(C + "/events", headers=READER).json()["events"]
        assert [event["type"] for event in visible] == ["runtime.status_changed"]
        assert visible[0]["data"] == {"status": "running"}
        with client.stream(
            "GET", C + "/event-stream", headers=OWNER, params={"after": cursor}
        ) as stream:
            assert stream.status_code == 200
            lines = stream.iter_lines()
            assert next(lines) == ": ready"
            assert next(lines) == ""
            assert next(lines).startswith("id: ")
            assert next(lines) == "event: character-event"
            event = json.loads(next(lines).removeprefix("data: "))
            assert event["event_id"] == new.json()["event_id"]
        wake = client.post(
            C + "/commands",
            headers={**OWNER, "Idempotency-Key": "wake"},
            json={"type": "wake", "args": {}},
        )
        assert wake.status_code == 202
        assert worker.tick(lease, START)
        with engine.begin() as connection:
            tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, START)
            for channel, conversation in (
                (FIXTURE_CHANNEL, FIXTURE_GROUP),
                (FIXTURE_TELEGRAM, FIXTURE_TELEGRAM_GROUP),
            ):
                Outbox(engine).enqueue(
                    tx,
                    channel_id=channel,
                    conversation_id=conversation,
                    idempotency_key=channel,
                    content={"text": "synthetic", "media_refs": []},
                    expires_at=START + timedelta(minutes=2),
                )
        for auth, channel, conversation in (
            (ONEBOT, FIXTURE_CHANNEL, FIXTURE_GROUP),
            (telegram, FIXTURE_TELEGRAM, FIXTURE_TELEGRAM_GROUP),
        ):
            claimed = client.post(
                C + "/deliveries/claim", headers=auth, json={"channel_id": channel, "limit": 1}
            )
            assert claimed.status_code == 200, claimed.text
            (message,) = claimed.json()["deliveries"]
            assert message["conversation_id"] == conversation
            armed = client.post(
                C + f"/deliveries/{message['delivery_id']}/begin",
                headers=auth,
                json={"lease_id": message["lease_id"]},
            )
            assert armed.status_code == 200, armed.text


def test_edit_and_delete_revoke_older_raw_content_without_losing_retry_keys(database):
    _, _, _, previous = database
    settings = replace(previous, runtime_enabled=True, integrations_enabled=True)
    message = {
        "channel_id": FIXTURE_CHANNEL,
        "conversation_id": FIXTURE_GROUP,
        "source_event_id": "post",
        "kind": "created",
        "platform_message_id": "same-message",
        "sender_id": "fixture",
        "occurred_at": START.isoformat(),
        "content": {"text": "obsolete original", "media_refs": []},
    }
    with start_http(settings, launch_worker=lambda _: None) as client:
        endpoint = C + "/messages/inbound"
        original = client.post(endpoint, headers=ONEBOT, json=message)
        assert original.status_code == 202
        changed = {
            **message,
            "source_event_id": "edit",
            "kind": "edited",
            "occurred_at": (START + timedelta(seconds=1)).isoformat(),
            "content": {"text": "revised text", "media_refs": []},
        }
        assert client.post(endpoint, headers=ONEBOT, json=changed).status_code == 202
        assert "obsolete original" not in client.get(C + "/events", headers=OWNER).text
        removed = {
            **changed,
            "source_event_id": "delete",
            "kind": "deleted",
            "sender_id": None,
            "content": {"text": None, "media_refs": []},
        }
        assert client.post(endpoint, headers=ONEBOT, json=removed).status_code == 202
        assert "revised text" not in client.get(C + "/events", headers=OWNER).text
        assert client.post(endpoint, headers=ONEBOT, json=message).json() == {
            "event_id": original.json()["event_id"],
            "duplicate": True,
        }
        revived = {**changed, "source_event_id": "late-edit"}
        assert (
            client.post(endpoint, headers=ONEBOT, json=revived).json()["code"]
            == "inbound_message_deleted"
        )
