import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from conftest import fixture_header, start_http
from psycopg import sql
from sqlalchemy import text

from digital_life.config import FIXTURE_CHANNEL, FIXTURE_CHARACTER, FIXTURE_GROUP, FIXTURE_PRIVATE
from digital_life.contracts import accepts_schema

CHARACTER = f"/v1/characters/{FIXTURE_CHARACTER}"
INBOUND = CHARACTER + "/messages/inbound"
EVENTS = CHARACTER + "/events"
STATE = CHARACTER + "/state"
COMMANDS = CHARACTER + "/commands"
OWNER = fixture_header(0)
READER = fixture_header(1)
CHANNEL = fixture_header(2)


def message(key, *, conversation=FIXTURE_GROUP, body="Synthetic message"):
    return {
        "channel_id": FIXTURE_CHANNEL,
        "conversation_id": conversation,
        "source_event_id": key,
        "kind": "created",
        "platform_message_id": key,
        "sender_id": "synthetic-person",
        "occurred_at": "2026-12-03T01:00:00Z",
        "content": {"text": body, "media_refs": []},
    }


def check_response(response, status, schema):
    assert response.status_code == status, response.text
    body = response.json()
    assert accepts_schema(schema, body), body
    return body


def test_w1_01_bootstraps_once(database):
    _, engine, _, settings = database
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM characters")).scalar_one() == 1
        assert connection.execute(text("SELECT count(*) FROM actor_grants")).scalar_one() == 3
    with start_http(settings) as client:
        capabilities = check_response(
            client.get("/v1/capabilities", headers=OWNER), 200, "Capabilities"
        )
        assert capabilities["enabled_commands"] == ["set_mode"]
        for _ in range(2):
            result = check_response(client.get(STATE, headers=OWNER), 200, "CharacterState")
            assert result["state_revision"] == 1
            assert result["runtime_status"] == "offline"
            assert result["sleep"]["cause"] == "manual"
        usage = check_response(client.get(CHARACTER + "/usage", headers=OWNER), 200, "DailyUsage")
        assert usage["call_count"] == usage["input_tokens"] == usage["output_tokens"] == 0
        assert check_response(client.get(EVENTS, headers=OWNER), 200, "EventPage")["events"] == []


def test_w1_02_atomic_duplicate_and_rollback(database):
    _, engine, _, settings = database
    with start_http(settings) as client:
        barrier = Barrier(2)

        def send():
            barrier.wait(timeout=4)
            return check_response(
                client.post(INBOUND, headers=CHANNEL, json=message("same")), 202, "EventAccepted"
            )

        with ThreadPoolExecutor(max_workers=2) as threads:
            futures = [threads.submit(send) for _ in range(2)]
            first, second = (future.result(timeout=6) for future in futures)
        assert first["event_id"] == second["event_id"]
        assert {first["duplicate"], second["duplicate"]} == {True, False}
        assert (
            client.post(INBOUND, headers=CHANNEL, json=message("same", body="Changed")).json()[
                "code"
            ]
            == "idempotency_conflict"
        )
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE inbox ADD CHECK (source_event_id <> 'rollback')"))
        assert client.post(INBOUND, headers=CHANNEL, json=message("rollback")).status_code == 500
        with engine.begin() as connection:
            for table in ("events", "inbox"):
                assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 1
            assert (
                connection.execute(text("SELECT high_water FROM character_streams")).scalar_one()
                == 1
            )
            connection.execute(
                text("ALTER TABLE inbox DROP CONSTRAINT inbox_source_event_id_check")
            )
        check_response(
            client.post(INBOUND, headers=CHANNEL, json=message("rollback")), 202, "EventAccepted"
        )


def test_w1_03_commit_order_empty_pages_and_scope(database):
    _, engine, _, settings = database
    with start_http(settings) as client, ThreadPoolExecutor(max_workers=1) as pool:
        original = client.get(STATE, headers=READER).json()["event_cursor"]
        with engine.begin() as connection:
            connection.execute(text("SELECT high_water FROM character_streams FOR UPDATE"))
            later = pool.submit(client.post, INBOUND, headers=CHANNEL, json=message("second"))
            deadline = time.monotonic() + 4
            waiting = False
            while not waiting and time.monotonic() < deadline:
                with engine.connect() as other:
                    waiting = other.execute(
                        text("""
                        SELECT EXISTS (
                            SELECT 1 FROM pg_stat_activity
                            WHERE datname = current_database() AND wait_event_type = 'Lock'
                            AND query LIKE 'SELECT high_water FROM character_streams%'
                        )
                        """)
                    ).scalar_one()
                time.sleep(0.02)
            assert waiting and not later.done()
            connection.execute(
                text("""
                INSERT INTO events (
                    character_id, sequence, event_id, type, source, occurred_at, recorded_at, data
                ) VALUES (
                    :character, 1, 'manual-first', 'fixture.event', 'fixture',
                    current_timestamp, current_timestamp, '{}'::jsonb
                )
                """),
                {"character": FIXTURE_CHARACTER},
            )
            connection.execute(text("UPDATE character_streams SET high_water = 1"))
        second = later.result(timeout=5).json()["event_id"]
        page = client.get(EVENTS, headers=READER, params={"after": original, "limit": 1}).json()
        assert page["has_more"] and page["events"][0]["event_id"] == "manual-first"
        page = client.get(EVENTS, headers=READER, params={"after": page["next_cursor"]}).json()
        assert not page["has_more"] and page["events"][0]["event_id"] == second
        assert (
            client.post(
                INBOUND, headers=CHANNEL, json=message("private", conversation=FIXTURE_PRIVATE)
            ).status_code
            == 202
        )
        hidden = client.get(EVENTS, headers=READER, params={"after": page["next_cursor"]}).json()
        assert hidden["events"] == [] and not hidden["has_more"]
        assert hidden["next_cursor"] != page["next_cursor"]
        assert (
            client.get(EVENTS, headers=OWNER, params={"after": hidden["next_cursor"]}).status_code
            == 410
        )
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE actor_grants SET scope_revision = 2 WHERE subject_id = 'fixture-reader'"
                )
            )
        error = client.get(EVENTS, headers=READER, params={"after": hidden["next_cursor"]})
        assert error.status_code == 410 and error.json()["code"] == "cursor_expired"


def test_w1_04_idempotent_scoped_operation_survives_restart(database):
    _, _, _, settings = database
    command = {"type": "set_mode", "args": {"mode": "eco"}, "if_revision": 1}
    headers = dict(OWNER, **{"Idempotency-Key": "fixture-mode"})
    with start_http(settings) as client:
        operation = check_response(
            client.post(COMMANDS, headers=headers, json=command), 202, "OperationAccepted"
        )
        assert client.post(COMMANDS, headers=headers, json=command).json() == operation
        conflict = client.post(
            COMMANDS, headers=headers, json=dict(command, args={"mode": "normal"})
        )
        assert conflict.status_code == 409
        assert client.get(operation["status_url"], headers=READER).status_code == 404
        unavailable = client.post(
            COMMANDS,
            headers=dict(OWNER, **{"Idempotency-Key": "wake"}),
            json={"type": "wake", "args": {}},
        )
        assert (
            unavailable.status_code == 503 and unavailable.json()["code"] == "feature_unavailable"
        )
        assert client.get(STATE).status_code == 401
        assert client.get(STATE, headers=CHANNEL).status_code == 403
    with start_http(settings) as client:
        status = check_response(
            client.get(operation["status_url"], headers=OWNER), 200, "Operation"
        )
        assert status == {"operation_id": operation["operation_id"], "status": "queued"}
        assert client.get(STATE, headers=OWNER).json()["mode"] == "on_demand"
        assert client.get(EVENTS, headers=OWNER).json()["events"] == []


def test_w1_05_database_outage_preserves_retry(database):
    admin, _, database_name, settings = database
    with start_http(settings) as client:
        first = client.post(INBOUND, headers=CHANNEL, json=message("before")).json()
        with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            driver = connection.connection.driver_connection
            name = sql.Identifier(database_name)
            driver.execute(sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS false").format(name))
            try:
                driver.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s",
                    (database_name,),
                )
                assert client.get(STATE, headers=OWNER).status_code == 503
                assert (
                    client.post(INBOUND, headers=CHANNEL, json=message("during")).status_code == 503
                )
            finally:
                driver.execute(sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS true").format(name))
        retry = client.post(INBOUND, headers=CHANNEL, json=message("before"))
        assert retry.json() == {"event_id": first["event_id"], "duplicate": True}
        assert (
            client.post(INBOUND, headers=CHANNEL, json=message("during")).json()["duplicate"]
            is False
        )
        assert len(client.get(EVENTS, headers=OWNER).json()["events"]) == 2
