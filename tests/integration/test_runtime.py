import time
from dataclasses import replace
from datetime import timedelta
from threading import Event

from conftest import START, fixture_header, start_http
from sqlalchemy import text

from digital_life.config import FIXTURE_CHARACTER
from digital_life.contracts import accepts_schema
from digital_life.runtime.worker import RuntimeWorker

C = f"/v1/characters/{FIXTURE_CHARACTER}"
ADMIN = fixture_header(0)
READER = fixture_header(1)
CHANNEL = fixture_header(2)


def post(client, key, kind, args=None, *, revision=None, headers=ADMIN):
    payload = {"type": kind, "args": args or {}}
    if revision is not None:
        payload["if_revision"] = revision
    result = client.post(
        C + "/commands",
        headers={**headers, "Idempotency-Key": key},
        json=payload,
    )
    assert result.status_code == 202, result.text
    return result.json()["status_url"]


def wait_for(read, expected):
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        result = read()
        if expected(result):
            return result
        Event().wait(0.02)
    raise AssertionError(f"Expected terminal result; got {result}")


def operation(client, path):
    result = wait_for(
        lambda: client.get(path, headers=ADMIN).json(),
        lambda row: row.get("status") in {"succeeded", "failed"},
    )
    assert accepts_schema("Operation", result)
    return result


def test_worker_preserves_checkpoint_and_inbound_when_stopped(database):
    _, engine, _, settings = database
    clock = [START]
    launched = []
    worker = RuntimeWorker(engine, FIXTURE_CHARACTER, lease_time=timedelta(seconds=8))
    initial = worker.acquire(clock[0])
    assert initial and worker.acquire(clock[0]) is None
    with start_http(
        replace(settings, runtime_enabled=True, poll_seconds=0.03),
        clock=lambda: clock[0],
        launch_worker=launched.append,
    ) as client:
        revision = client.get(C + "/state", headers=ADMIN).json()["state_revision"]
        wake = post(client, "wake-first", "wake", revision=revision)
        assert worker.tick(initial, clock[0])
        assert operation(client, wake)["status"] == "succeeded"
        asleep = post(client, "sleep", "force_sleep")
        assert worker.tick(initial, clock[0])
        assert operation(client, asleep)["status"] == "succeeded"
        resumed = post(client, "resume", "resume")
        assert worker.tick(initial, clock[0])
        assert operation(client, resumed)["status"] == "succeeded"
        clock[0] = START + timedelta(seconds=2)
        close = post(client, "stop", "prepare_shutdown")
        assert not worker.tick(initial, clock[0])
        assert operation(client, close)["status"] == "succeeded"
        worker.release(initial, clock[0])
        state = client.get(C + "/state", headers=ADMIN).json()
        assert state["runtime_status"] == "offline"
        assert state["sleep"]["cause"] == "planned_stop"
        received = client.post(
            C + "/messages/inbound",
            headers=CHANNEL,
            json={
                "channel_id": "sim-chat-account",
                "conversation_id": "sim-group",
                "source_event_id": "quiet-night",
                "kind": "created",
                "platform_message_id": "quiet-night",
                "sender_id": "sim-person",
                "occurred_at": clock[0].isoformat(),
                "content": {"text": "合成夜间测试", "media_refs": []},
            },
        )
        assert received.status_code == 202
        next_wake = post(client, "wake-next", "wake", revision=state["state_revision"])
        wait_for(lambda: list(launched), bool)
        assert client.get(next_wake, headers=ADMIN).json()["status"] == "queued"
        clock[0] = START + timedelta(seconds=4)
        replacement = worker.acquire(clock[0])
        assert replacement and replacement.epoch > initial.epoch
        assert not worker.tick(initial, clock[0])
        for _ in range(2):
            assert worker.tick(replacement, clock[0])
        assert operation(client, next_wake)["status"] == "succeeded"
        state = client.get(C + "/state", headers=ADMIN).json()
        assert accepts_schema("CharacterState", state) and state["sleep"]["phase"] == "awake"
        events = client.get(C + "/events", headers=ADMIN).json()["events"]
        assert [
            item["data"]["status"] for item in events if item["type"] == "runtime.status_changed"
        ] == ["running", "stopping", "offline", "starting", "running"]
        assert sum(event["type"] == "message.received" for event in events) == 1
        assert all(accepts_schema("CharacterEvent", event) for event in events)
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM sleep_settlements")).scalar_one() == 3


def test_alarm_cancel_missed_and_one_effective_launch(database):
    _, _, _, settings = database
    clock = [START]
    launches = []
    with start_http(
        replace(settings, runtime_enabled=True, poll_seconds=0.025, alarm_grace_seconds=2),
        clock=lambda: clock[0],
        launch_worker=launches.append,
    ) as client:
        when = START + timedelta(seconds=5)
        first = operation(
            client, post(client, "first", "set_wake_alarm", {"wake_at": when.isoformat()})
        )
        first_alarm = first["result"]["alarm"]["alarm_id"]
        second = operation(
            client, post(client, "second", "set_wake_alarm", {"wake_at": when.isoformat()})
        )
        second_alarm = second["result"]["alarm"]["alarm_id"]
        assert (
            client.get(f"{C}/wake-alarms/{first_alarm}", headers=ADMIN).json()["status"]
            == "cancelled"
        )
        assert client.get(f"{C}/wake-alarms/{second_alarm}", headers=READER).status_code == 403
        assert client.get(C + "/state", headers=READER).json()["wake_alarm"] is None
        assert client.get(C + "/events", headers=READER).json()["events"] == []
        clock[0] = when + timedelta(seconds=3)

        def read():
            return client.get(f"{C}/wake-alarms/{second_alarm}", headers=ADMIN).json()

        missed = wait_for(read, lambda row: row.get("status") == "missed")
        assert accepts_schema("WakeAlarm", missed)
        assert launches == []
        next_alarm = operation(
            client,
            post(
                client,
                "last",
                "set_wake_alarm",
                {"wake_at": (clock[0] + timedelta(seconds=5)).isoformat()},
            ),
        )["result"]["alarm"]
        clock[0] += timedelta(seconds=7)
        wait_for(lambda: list(launches), bool)
        assert len(launches) == 1
        cancelled = operation(
            client,
            post(client, "late-cancel", "cancel_wake_alarm", {"alarm_id": next_alarm["alarm_id"]}),
        )
        assert cancelled["error"]["code"] == "wake_alarm_already_fired"
        assert (
            client.get(f"{C}/wake-alarms/{next_alarm['alarm_id']}", headers=ADMIN).json()["status"]
            == "fired"
        )


def test_expired_holder_cannot_write_after_worker_reacquires(database):
    _, engine, _, _ = database
    worker = RuntimeWorker(engine, FIXTURE_CHARACTER, lease_time=timedelta(seconds=2))
    stale = worker.acquire(START)
    assert stale
    replacement = worker.acquire(START + timedelta(seconds=2))
    assert replacement and replacement.epoch == stale.epoch + 1
    assert not worker.tick(stale, START + timedelta(seconds=2))
    worker.release(stale, START + timedelta(seconds=2))
    assert worker.tick(replacement, START + timedelta(seconds=3))
