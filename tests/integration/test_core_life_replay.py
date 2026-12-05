from dataclasses import replace
from datetime import timedelta

import pytest
from conftest import START, fixture_header, start_http
from sqlalchemy import text

from digital_life.adapters.storage.repository import utc_text
from digital_life.config import (
    FIXTURE_CHANNEL,
    FIXTURE_CHARACTER,
    FIXTURE_GROUP,
    FIXTURE_TELEGRAM,
    FIXTURE_TELEGRAM_GROUP,
)
from digital_life.contracts import BASELINE
from digital_life.entrypoints.seed import seed_fixture
from digital_life.runtime.life import advance_life
from digital_life.runtime.store import RuntimeTransaction
from digital_life.runtime.worker import RuntimeWorker
from digital_life.world.policy import NOODLE_STOCK
from digital_life.world.room import Room

CHARACTER = f"/v1/characters/{FIXTURE_CHARACTER}"
OWNER = fixture_header(0)
TELEGRAM_TOKEN = b"t" * 32
CHANNELS = (
    (FIXTURE_CHANNEL, FIXTURE_GROUP, fixture_header(2)),
    (
        FIXTURE_TELEGRAM,
        FIXTURE_TELEGRAM_GROUP,
        {"Authorization": f"Bearer {TELEGRAM_TOKEN.decode()}"},
    ),
)


def send_fixture_messages(client, minute, when):
    for channel, conversation, auth in CHANNELS:
        key = f"core-replay-{minute}"
        response = client.post(
            CHARACTER + "/messages/inbound",
            headers=auth,
            json={
                "channel_id": channel,
                "conversation_id": conversation,
                "kind": "created",
                "source_event_id": key,
                "platform_message_id": key,
                "sender_id": "fixture-visitor",
                "occurred_at": utc_text(when),
                "content": {"text": "今天怎样？", "media_refs": []},
            },
        )
        assert response.status_code == 202 and not response.json()["duplicate"], response.text


@pytest.mark.parametrize("expected", BASELINE["core_replay"]["modes"], ids=lambda item: item["id"])
def test_core_completes_48h_without_presentation_and_reports_actual_ledger(database, expected):
    mode = expected["id"]
    _, engine, _, baseline = database
    settings = replace(
        baseline,
        life_enabled=True,
        runtime_enabled=True,
        integrations_enabled=True,
        tokens=(*baseline.tokens, ("fixture-telegram", TELEGRAM_TOKEN)),
    )
    with engine.begin() as connection:
        seed_fixture(connection, integrations=True)
        # 固定两天回放的食材输入，维持各模式的用量与活动对照。
        pantry = Room.load(RuntimeTransaction(connection, FIXTURE_CHARACTER, START))
        pantry.inventory.update(instant_noodles=2, water_units=4)
        pantry.objects["noodles"]["unopened"] = list(NOODLE_STOCK[:2])
        pantry.save()
        connection.execute(
            text("""
            UPDATE actor_grants SET capabilities = ARRAY['channel.inbound', 'channel.outbound']
            WHERE subject_id = 'fixture-channel'
            """)
        )

    worker = RuntimeWorker(
        engine,
        FIXTURE_CHARACTER,
        lease_time=timedelta(minutes=11),
        advance=lambda tx: advance_life(tx, simulated_social=True),
    )
    lease = worker.acquire(START)
    assert lease
    now = START
    with start_http(settings, clock=lambda: now, launch_worker=lambda _: None) as client:
        for command, args in (("set_mode", {"mode": mode}), ("wake", {})):
            reply = client.post(
                CHARACTER + "/commands",
                headers={**OWNER, "Idempotency-Key": f"core-replay-{command}"},
                json={"type": command, "args": args},
            )
            assert reply.status_code == 202 and worker.tick(lease, now), reply.text
            assert (
                client.get(reply.json()["status_url"], headers=OWNER).json()["status"]
                == "succeeded"
            )

        # 固定为上海时区上午、下午和夜间的双渠道来信。推进虚拟时钟，走常规租约、收件和工作器。
        inbound_minutes = (90, 210, 960, 1530, 1650, 2400)
        for minute in range(10, 48 * 60 + 1, 10):
            now = START + timedelta(minutes=minute)
            if minute in inbound_minutes:
                send_fixture_messages(client, minute, now)
            assert worker.tick(lease, now), minute

        plugins = client.get(CHARACTER + "/presentation-plugins", headers=OWNER).json()["plugins"]
        assert plugins and all(not plugin["enabled"] for plugin in plugins)
        # 48 小时从首日 09:00 开始，跨过三个日历日期，逐日使用公开用量 API 取账。
        usage = []
        for offset in range(3):
            day = (START + timedelta(days=offset)).date().isoformat()
            response = client.get(CHARACTER + "/usage", headers=OWNER, params={"day": day})
            assert response.status_code == 200
            usage.append(response.json())

    with engine.connect() as connection:
        checkpoints = connection.execute(
            text("SELECT project->'checkpoints' FROM room_states")
        ).scalar_one()
        completed = connection.execute(
            text("""
            SELECT kind, COUNT(*) FROM room_activities WHERE status = 'completed' GROUP BY kind
        """)
        ).all()
        completed_receipts = dict(
            connection.execute(
                text("""
                SELECT a.kind, COUNT(*) FROM room_activities a
                JOIN cognition_decisions d ON d.character_id=a.character_id
                  AND d.decision_id=a.decision_id AND d.kind=a.kind
                JOIN events e ON e.character_id=a.character_id
                  AND e.data->>'decision_id'=d.decision_id AND e.data->>'activity_id'=a.activity_id
                WHERE a.status='completed' AND e.type='room.action_result' AND e.data->>'result'='completed'
                GROUP BY a.kind
            """)
            ).all()
        )
        sleep_cycles = connection.execute(
            text("SELECT COUNT(*) FROM sleep_settlements WHERE ended_at > started_at")
        ).scalar_one()
        inbox = connection.execute(text("SELECT COUNT(*) FROM inbox")).scalar_one()
        calls_by_lane = dict(
            connection.execute(
                text("""
            SELECT lane, COUNT(*) FROM model_budget_requests WHERE started_at IS NOT NULL GROUP BY lane
        """)
            ).all()
        )
        asleep_calls = connection.execute(
            text("""
            SELECT COUNT(*) FROM model_budget_requests AS calls
            JOIN sleep_settlements AS sleep ON calls.character_id = sleep.character_id
              AND calls.started_at >= sleep.started_at AND calls.started_at < sleep.ended_at
        """)
        ).scalar_one()

    activities = dict(completed)
    assert completed_receipts == activities
    assert [item["revision"] for item in checkpoints] == [1, 2, 3, 4, 5]
    assert [item["day"] for item in checkpoints] == ["2026-12-03"] * 3 + ["2026-12-04"] * 2
    assert sleep_cycles == BASELINE["core_replay"]["sleep_cycles"]
    assert (
        inbox == BASELINE["core_replay"]["inbound_messages"] == len(CHANNELS) * len(inbound_minutes)
    )
    assert len(checkpoints) == BASELINE["core_replay"]["project_checkpoints"]
    assert activities["eat_noodles"] == 2
    assert {"read", "clean", "craft", "use_phone", "use_computer", "bathroom"} <= activities.keys()
    assert asleep_calls == 0 and all(not day["cost_microunits"] for day in usage)
    assert calls_by_lane.get("background", 0) == expected["background_calls"]
    assert calls_by_lane.get("human", 0) == expected["human_calls"]
    assert sum(day["input_tokens"] for day in usage) == expected["input_tokens"]
    assert sum(day["output_tokens"] for day in usage) == expected["output_tokens"]
    assert sum(calls_by_lane.values()) == sum(day["call_count"] for day in usage)
    assert all(not day["unreported_call_count"] for day in usage)
    print(
        f"{mode} | {sleep_cycles} | {len(checkpoints)} | {inbox} | "
        f"{calls_by_lane.get('human', 0)} | {calls_by_lane.get('background', 0)} | "
        f"{sum(day['input_tokens'] for day in usage)} | {sum(day['output_tokens'] for day in usage)}"
    )
