from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from digital_life.adapters.storage.repository import Repository
from digital_life.cognition.runtime import choose_room_activity
from digital_life.config import FIXTURE_CHANNEL, FIXTURE_CHARACTER, FIXTURE_GROUP
from digital_life.contracts import accepts_schema
from digital_life.runtime.life import advance_life
from digital_life.runtime.store import RuntimeTransaction, read_alarm
from digital_life.runtime.worker import RuntimeWorker
from digital_life.world.diary import diary_page, remember_page, write_diary_revision
from digital_life.world.game import progress_game
from digital_life.world.locations import REQUIREMENTS, Locations
from digital_life.world.policy import ACTIVITIES, INITIAL_INVENTORY, NOODLE_STOCK
from digital_life.world.projection import project_current_activity
from digital_life.world.room import ActivityIntent, Room, advance_room

START = datetime.fromisoformat("2026-12-03T01:00:00Z")
CHARACTER = {"character": FIXTURE_CHARACTER}


def seed_awake(engine):
    with engine.begin() as connection:
        connection.execute(
            text("""
            UPDATE characters SET sleep_phase = 'awake', sleep_cause = NULL, sleep_since = NULL,
                sleep_cycle = NULL, runtime_status = 'running'
            WHERE character_id = :character
        """),
            CHARACTER,
        )


def tick(engine, when, *, sleep=None, cause=None, advance=True, cat_enabled=False, locations=None):
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, when)
        if sleep:
            tx.sleep(sleep, cause)
        if advance:
            advance_room(tx, cat_enabled=cat_enabled, locations=locations)
        return tx.state


def snapshot(engine):
    with engine.begin() as connection:
        return (
            connection.execute(
                text("SELECT * FROM room_states WHERE character_id = :character"), CHARACTER
            )
            .mappings()
            .one()
        )


def count(engine, query):
    with engine.begin() as connection:
        return connection.execute(text(query), CHARACTER).scalar_one()


@pytest.mark.parametrize("kind", sorted(ACTIVITIES))
def test_activity_catalog_blocks_missing_resources_and_settles_once(database, kind):
    _, engine, _, _ = database
    seed_awake(engine)
    spec = ACTIVITIES[kind]
    day = START.date().isoformat()
    key = f"catalog:{kind}"
    supplies = {name: amount for name, amount in spec.materials}
    if kind == "assemble_model":
        supplies["model_kits"] = 1
    objects = frozenset(
        item for options in REQUIREMENTS.values() for group in options for item in group
    )
    locations = Locations("scenes", {"room": objects})

    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, START)
        room = Room.load(tx)
        room.meter(cat_enabled=True)
        content = None
        if kind == "write_diary":
            content = {"diary_day": day, "timezone": tx.state["world_timezone"], "finalize": True}
        elif kind == "read_diary":
            previous_day = START.date() - timedelta(days=1)
            write_diary_revision(
                tx, previous_day, ZoneInfo(tx.state["world_timezone"]), finalized=True
            )
            content = remember_page(
                diary_page(connection, FIXTURE_CHARACTER, day=previous_day), None
            )
        intent = ActivityIntent(kind, key, content=content)
        room.locations = Locations("scenes", {})
        room.inventory.update({name: 0 for name in supplies})
        if kind in ("brew_coffee", "drink_coffee"):
            room.objects["coffee"] = {
                "day": day,
                "stage": "grounds" if kind == "brew_coffee" else "cup",
                "location_id": "room",
            }
        assert not choose_room_activity(room, (intent,))
        room.locations = locations
        if supplies:
            assert not choose_room_activity(room, (intent,))
        assert not tx.state["activity"] and tx.position == 0
        room.inventory.update(supplies)
        assert choose_room_activity(room, (intent,))
        assert not choose_room_activity(room, (replace(intent, key=key + ":retry"),))
        original = room.activities(spec.lane)[0]
        assert all(room.inventory[item] == 0 for item in supplies)
        room.save()
        if kind in ("prepare_noodles", "eat_noodles"):
            display = project_current_activity(connection, FIXTURE_CHARACTER, tx.state["activity"])
            assert accepts_schema("LifeActivity", display)
            assert display["noodle_timeline"]["product"]["id"] == "master-kong-pickled-mustard"
            assert display["noodle_timeline"]["product"]["drain"] is False

    end = START + timedelta(seconds=spec.duration)
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, end)
        room = Room.load(tx)
        room.locations = locations
        if kind == "game":
            progress_game(room.objects["game"], end)
        room.finish(dict(original), day)
        room.save()

    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, end)
        room = Room.load(tx)
        room.locations = locations
        watermark = tx.position
        room.finish(dict(original), day)
        assert tx.position == watermark
        assert not choose_room_activity(room, (intent,))
        assert room.activities(spec.lane, "completed")[0]["result_summary"]
        assert not room.activities(spec.lane)
        assert (
            connection.execute(text("SELECT count(*) FROM room_resource_claims")).scalar_one() == 0
        )
        assert (
            connection.execute(
                text("""
            SELECT count(*) FROM events WHERE type='room.action_result'
              AND data->>'activity_id'=:id AND data->>'result'='completed'
            """),
                {"id": original["activity_id"]},
            ).scalar_one()
            == 1
        )


@pytest.mark.parametrize(
    ("kind", "hour", "energy", "duration", "gain"),
    [
        ("wash_up", 8, 75, 4, 0),
        ("short_rest", 13, 30, 18, 15),
        ("stretch", 17, 60, 3, 0),
    ],
)
def test_day_routine_changes_real_state_once(database, kind, hour, energy, duration, gain):
    _, engine, _, _ = database
    seed_awake(engine)
    at = START + timedelta(days=1, hours=hour - 9)
    day = "2026-12-04"
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, at)
        room = Room.load(tx)
        room.body["energy"] = energy
        room.objects["meal_day"] = day
        room.save()
        advance_life(tx)
        assert tx.state["activity"]["kind"] == kind
    for when in (at + timedelta(minutes=duration), at + timedelta(minutes=duration, seconds=1)):
        with engine.begin() as connection:
            advance_life(RuntimeTransaction(connection, FIXTURE_CHARACTER, when))
    after = snapshot(engine)
    assert after["objects"]["daily_routines"][kind] == day
    with engine.begin() as connection:
        # 可重复推进时钟，但同一个生活活动只能产生一次完成回执和身体变化。
        reports = (
            connection.execute(
                text("""
            SELECT data FROM events WHERE type='room.operation_recorded'
              AND data->>'activity_kind'=:kind AND data->>'phase'='completed'
            """),
                {"kind": kind},
            )
            .scalars()
            .all()
        )
        (report,) = reports
        assert report["decision_id"]
        result = report["result"]
        assert result["energy_after"] - result["energy_before"] == gain
        assert after["body"]["energy"] == result["energy_after"]


def test_w3_two_day_life_consumes_materials_once_and_continues_same_draft(database):
    _, engine, _, _ = database
    seed_awake(engine)
    # Three real draft checkpoints on day one.
    for minute in [0, 8, 9, 17, 18, 26]:
        tick(engine, START + timedelta(minutes=minute))
    checks = snapshot(engine)["project"]["checkpoints"]
    assert len(checks) == 3
    assert all(check["day"] == "2026-12-03" and check["text"] for check in checks)
    assert count(engine, "SELECT count(*) FROM events WHERE type = 'room.goal_selected'") == 1

    # The kettle runs while a primary activity is allowed to use the hands.
    for minute in [120, 122, 125, 126, 129, 130, 135, 135]:
        tick(engine, START + timedelta(minutes=minute))
    first = snapshot(engine)
    assert first["inventory"]["instant_noodles"] == len(NOODLE_STOCK) - 1
    assert first["inventory"]["water_units"] == INITIAL_INVENTORY["water_units"] - 1
    assert first["inventory"]["ready_noodles"] == 0
    assert first["objects"]["meal_day"] == "2026-12-03"
    assert (
        count(
            engine,
            """
        SELECT count(*) FROM room_activities
        WHERE kind = 'eat_noodles' AND status = 'completed'
    """,
        )
        == 1
    )

    stop = datetime.fromisoformat("2026-12-03T15:45:00Z")
    tick(engine, stop, sleep="forced_sleep", cause="planned_stop")
    night = datetime.fromisoformat("2026-12-03T17:10:00Z")
    message = {
        "channel_id": FIXTURE_CHANNEL,
        "conversation_id": FIXTURE_GROUP,
        "kind": "created",
        "source_event_id": "synthetic-night",
        "occurred_at": "2026-12-03T17:10:00Z",
        "content": {"text": "Tomorrow?", "media_refs": []},
    }
    repository = Repository(engine)
    stored, repeated = repository.record_inbound(
        FIXTURE_CHARACTER, "fixture-channel", message, night
    )
    assert not repeated
    assert repository.record_inbound(FIXTURE_CHARACTER, "fixture-channel", message, night) == (
        stored,
        True,
    )
    assert snapshot(engine)["project"]["checkpoints"] == checks

    morning = START + timedelta(days=1)
    woke = tick(engine, morning, sleep="awake")
    assert woke["activity"]["kind"] == "bathroom"
    assert snapshot(engine)["project"]["checkpoints"] == checks
    tick(engine, morning + timedelta(minutes=5))
    assert tick(engine, morning + timedelta(minutes=6))["activity"]["kind"] == "prepare_noodles"
    for minute in [9, 10, 15]:
        tick(engine, morning + timedelta(minutes=minute))
    resumed = tick(engine, morning + timedelta(minutes=16))
    assert resumed["activity"]["kind"] == "draft"
    assert resumed["activity"]["progress"]["current"] == 3
    assert accepts_schema("Activity", resumed["activity"])
    tick(engine, morning + timedelta(minutes=24))
    second = snapshot(engine)
    assert second["project"]["id"] == first["project"]["id"]
    assert second["project"]["checkpoints"][:3] == checks
    assert second["project"]["checkpoints"][3]["day"] == "2026-12-04"
    assert second["inventory"]["instant_noodles"] == len(NOODLE_STOCK) - 2
    assert second["inventory"]["water_units"] == INITIAL_INVENTORY["water_units"] - 2
    assert (
        count(
            engine,
            """
        SELECT count(*) FROM room_activities WHERE kind = 'eat_noodles' AND status = 'completed'
    """,
        )
        == 2
    )
    assert second["objects"]["noodles"] == {
        "unopened": list(NOODLE_STOCK[2:]),
        "prepared": [],
        "activities": {},
    }
    with engine.connect() as connection:
        values = connection.execute(
            text("""
                SELECT data->'result'->>'product_id', data->'result'->>'result'
                FROM events WHERE type = 'room.operation_recorded'
                    AND data->>'activity_kind' IN ('prepare_noodles', 'eat_noodles')
                ORDER BY sequence
                """)
        ).all()
    assert values == [
        ("master-kong-pickled-mustard", "broth_kept"),
        ("master-kong-pickled-mustard", "discarded"),
        ("indomie-mi-goreng", "drained"),
        ("indomie-mi-goreng", "discarded"),
    ]
    assert count(engine, "SELECT count(*) FROM sleep_settlements") == 1
    assert count(engine, "SELECT count(*) FROM inbox") == 1


def test_missing_product_stock_adds_named_noodles_once_without_resetting_other_inventory(database):
    _, engine, _, _ = database
    seed_awake(engine)
    with engine.begin() as connection:
        room = Room.load(RuntimeTransaction(connection, FIXTURE_CHARACTER, START))
        room.objects.pop("noodles")
        room.inventory.update(instant_noodles=1, water_units=1, tea_leaves=0)
        room.save()
    for _ in range(2):
        with engine.begin() as connection:
            room = Room.load(RuntimeTransaction(connection, FIXTURE_CHARACTER, START))
            assert room.objects["noodles"]["unopened"] == [NOODLE_STOCK[0], *NOODLE_STOCK[2:]]
            assert (
                room.inventory["instant_noodles"]
                == room.inventory["water_units"]
                == len(NOODLE_STOCK) - 1
            )
            assert not room.inventory["tea_leaves"]


def test_w3_paused_draft_retains_same_id_and_cannot_complete_while_inactive(database):
    _, engine, _, _ = database
    seed_awake(engine)
    before = tick(engine, START)["activity"]
    tick(engine, START + timedelta(minutes=2), sleep="forced_sleep", cause="manual", advance=False)
    when = START + timedelta(hours=1)
    resumed = tick(engine, when, sleep="awake")["activity"]
    assert resumed["activity_id"] == before["activity_id"]
    assert resumed["status"] == "running"
    assert resumed["progress"]["current"] == 0
    tick(engine, when + timedelta(minutes=7))
    assert not snapshot(engine)["project"]["checkpoints"]
    tick(engine, when + timedelta(minutes=8))
    assert len(snapshot(engine)["project"]["checkpoints"]) == 1
    assert count(engine, "SELECT count(*) FROM room_resource_claims") == 0


def test_w3_known_background_timer_finishes_during_sleep_without_consuming_again(database):
    _, engine, _, _ = database
    seed_awake(engine)
    start = START + timedelta(hours=2)
    active = tick(engine, start)["activity"]
    assert active["kind"] == "draft"
    assert count(engine, "SELECT count(*) FROM room_resource_claims") == 3
    tick(engine, start + timedelta(minutes=1), sleep="forced_sleep", cause="manual", advance=False)
    at = start + timedelta(minutes=3)
    for _ in range(2):
        tick(engine, at)
    state = snapshot(engine)
    assert state["inventory"]["hot_water"] == 1
    assert state["inventory"]["water_units"] == INITIAL_INVENTORY["water_units"] - 1
    assert state["inventory"]["instant_noodles"] == len(NOODLE_STOCK)
    assert not state["project"]["checkpoints"]
    assert count(engine, "SELECT count(*) FROM room_resource_claims") == 0
    assert (
        count(
            engine,
            """
        SELECT count(*) FROM room_activities WHERE status = 'completed' AND kind = 'boil_water'
    """,
        )
        == 1
    )


def test_w3_natural_sleep_wakes_and_forced_sleep_waits_for_control(database):
    _, engine, _, _ = database
    seed_awake(engine)
    bedtime = datetime.fromisoformat("2026-12-03T15:00:00Z")
    assert tick(engine, bedtime)["sleep_phase"] == "sleeping"
    morning = datetime.fromisoformat("2026-12-03T23:00:00Z")
    assert tick(engine, morning)["sleep_phase"] == "awake"
    tick(engine, morning, sleep="forced_sleep", cause="manual")
    assert tick(engine, morning + timedelta(hours=2))["sleep_phase"] == "forced_sleep"
    assert count(engine, "SELECT count(*) FROM sleep_settlements") == 1


@pytest.mark.parametrize(
    "scenario", ["large_glass", "ordinary_glass", "manual_sleep", "no_toilet", "alarm"]
)
def test_w3_night_bathroom_follows_bedtime_water_and_sleep_controls(database, scenario):
    _, engine, _, _ = database
    seed_awake(engine)
    evening = datetime.fromisoformat("2026-12-03T14:32:00Z")
    bedtime = evening.replace(hour=15, minute=0)
    room_objects = {"bed", "desk", "water_cup"}
    inventories = {"room": frozenset(room_objects)}
    if scenario != "no_toilet":
        inventories["washroom"] = frozenset({"toilet"})
    locations = Locations("scenes", inventories)
    with engine.begin() as connection:
        room = Room.load(RuntimeTransaction(connection, FIXTURE_CHARACTER, evening))
        room.objects.update(meal_day="2026-12-03", tea_day="2026-12-03")
        room.body["bathroom_need"] = 44
        if scenario == "ordinary_glass":
            room.objects["drinks"] = [{"ml": 240, "at": (evening - timedelta(hours=2)).isoformat()}]
        room.save()
    assert tick(engine, evening, locations=locations)["activity"]["kind"] == "drink_water"
    tick(engine, evening + timedelta(minutes=2), locations=locations)
    volume = snapshot(engine)["objects"]["drinks"][-1]["ml"]
    assert volume == (240 if scenario == "ordinary_glass" else 420)

    forced = scenario == "manual_sleep"
    asleep = "forced_sleep" if forced else "sleeping"
    at_bedtime = tick(
        engine,
        bedtime,
        sleep="forced_sleep" if forced else None,
        cause="manual" if forced else None,
        locations=locations,
    )
    assert at_bedtime["sleep_phase"] == asleep
    assert (
        tick(engine, bedtime + timedelta(minutes=39), locations=locations)["sleep_phase"] == asleep
    )
    wake = bedtime + timedelta(minutes=40)
    night = tick(engine, wake, locations=locations)
    if scenario in {"ordinary_glass", "manual_sleep", "no_toilet"}:
        assert night["sleep_phase"] == asleep
        assert tick(engine, wake + timedelta(hours=1), locations=locations)["sleep_phase"] == asleep
        assert count(engine, "SELECT count(*) FROM room_activities WHERE kind='bathroom'") == 0
        return
    assert night["sleep_phase"] == "awake"
    assert night["activity"]["kind"] == "bathroom"
    assert night["activity"]["location_id"] == "washroom"
    with engine.begin() as connection:
        view = project_current_activity(connection, FIXTURE_CHARACTER, night["activity"])
        assert view["night_trip"] and accepts_schema("LifeActivity", view)
        if scenario == "alarm":
            alarm_time = wake + timedelta(minutes=4)
            tx = RuntimeTransaction(connection, FIXTURE_CHARACTER, alarm_time)
            tx.set_alarm(alarm_time)
            tx.resolve_alarm(read_alarm(connection, FIXTURE_CHARACTER), "fired")
    assert tick(engine, wake + timedelta(minutes=4), locations=locations)["sleep_phase"] == "awake"
    returned = tick(engine, wake + timedelta(minutes=5), locations=locations)
    assert returned["activity"]["status"] == "completed"
    assert returned["sleep_phase"] == ("awake" if scenario == "alarm" else "sleeping")
    assert snapshot(engine)["body"]["bathroom_need"] == 0
    tick(engine, wake + timedelta(minutes=55), locations=locations)
    assert count(engine, "SELECT count(*) FROM room_activities WHERE kind='bathroom'") == 1


def test_w3_room_policy_runs_through_owned_worker_lease(database):
    _, engine, _, _ = database
    seed_awake(engine)
    worker = RuntimeWorker(
        engine, FIXTURE_CHARACTER, lease_time=timedelta(minutes=15), advance=advance_room
    )
    lease = worker.acquire(START)
    assert lease is not None
    assert worker.tick(lease, START)
    assert worker.tick(lease, START + timedelta(minutes=8))
    result = snapshot(engine)["project"]["checkpoints"]
    assert [checkpoint["revision"] for checkpoint in result] == [1]
    worker.release(lease, START + timedelta(minutes=9))
    assert not worker.tick(lease, START + timedelta(minutes=10))
    assert snapshot(engine)["project"]["checkpoints"] == result


def test_w3_admin_wake_during_bedtime_remains_observable(database):
    _, engine, _, _ = database
    seed_awake(engine)
    bedtime = datetime.fromisoformat("2026-12-03T15:00:00Z")
    assert tick(engine, bedtime)["sleep_phase"] == "sleeping"
    wake_at = bedtime + timedelta(minutes=10)
    assert tick(engine, wake_at, sleep="awake")["sleep_phase"] == "awake"
    assert tick(engine, wake_at + timedelta(minutes=1))["sleep_phase"] == "awake"
    assert tick(engine, wake_at + timedelta(minutes=30))["sleep_phase"] == "sleeping"


@pytest.mark.parametrize(
    ("action", "ingredients", "vouchers", "minutes"),
    [("cook", 1, 1, 20), ("order_food", 0, 1, 25), (None, 0, 0, 25)],
)
def test_w3_meal_fallback_tracks_available_materials_and_real_completion(
    database, action, ingredients, vouchers, minutes
):
    _, engine, _, _ = database
    seed_awake(engine)
    lunch = START + timedelta(hours=2)
    with engine.begin() as connection:
        room = Room.load(RuntimeTransaction(connection, FIXTURE_CHARACTER, lunch))
        room.inventory.update(
            instant_noodles=0, meal_ingredients=ingredients, meal_vouchers=vouchers
        )
        room.save()

    tick(engine, lunch)
    tick(engine, lunch)
    inventory = snapshot(engine)["inventory"]
    assert inventory["meal_ingredients"] == ingredients - int(action == "cook")
    assert inventory["meal_vouchers"] == vouchers - int(action == "order_food")
    assert inventory["ready_meals"] == 0
    # 外卖的后台计时可在休眠中结算，炊事在到期前不会产生库存或完成回执。
    if action == "order_food":
        tick(engine, lunch + timedelta(minutes=1), sleep="forced_sleep", cause="manual")
    finished_at = lunch + timedelta(minutes=minutes)
    tick(engine, finished_at - timedelta(seconds=1))
    assert snapshot(engine)["inventory"]["ready_meals"] == 0
    tick(engine, finished_at)
    if action is None:
        assert snapshot(engine)["inventory"]["ready_meals"] == 0
        assert snapshot(engine)["objects"]["meal_day"] is None
    else:
        assert snapshot(engine)["inventory"]["ready_meals"] == 1
        first_bite = finished_at + timedelta(minutes=1)
        state = tick(engine, first_bite, sleep="awake")
        assert state["activity"]["kind"] == "eat_meal"
        tick(engine, first_bite + timedelta(minutes=10))
        assert snapshot(engine)["inventory"]["ready_meals"] == 0
        assert snapshot(engine)["objects"]["meal_day"] == lunch.date().isoformat()
    with engine.connect() as connection:
        meals = connection.execute(
            text("""
            SELECT kind, status FROM room_activities
            WHERE kind IN ('cook', 'order_food', 'eat_meal') ORDER BY started_at
            """)
        ).all()
    assert meals == ([(action, "completed"), ("eat_meal", "completed")] if action else [])


def prepare_leisure(engine, when):
    seed_awake(engine)
    with engine.begin() as connection:
        room = Room.load(RuntimeTransaction(connection, FIXTURE_CHARACTER, when))
        room.project["checkpoints"] = [
            {"day": "2026-12-03", "revision": revision} for revision in range(1, 6)
        ]
        room.objects.update(meal_day="2026-12-03", clean_day="2026-12-03", tea_day="2026-12-03")
        room.save()


def test_w3_game_has_real_frames_and_resume_keeps_activity_and_receipt(database):
    _, engine, _, _ = database
    evening = START + timedelta(hours=9)
    prepare_leisure(engine, evening)
    first = tick(engine, evening)["activity"]
    assert first["kind"] == "game" and first["game"]["frame"] == 1
    assert accepts_schema("Activity", first)
    active = tick(engine, evening + timedelta(seconds=35))["activity"]
    assert active["game"]["frame"] == 8 and active["game"]["hand_inputs"] > 0
    sleep = evening + timedelta(seconds=40)
    paused = tick(engine, sleep, sleep="forced_sleep", cause="manual")["activity"]
    assert paused["status"] == "paused" and paused["game"] == active["game"]
    morning = evening + timedelta(hours=1)
    resumed = tick(engine, morning, sleep="awake")["activity"]
    assert resumed["activity_id"] == first["activity_id"] and resumed["game"] == active["game"]
    finished_at = morning + timedelta(seconds=5 * (48 - active["game"]["frame"]))
    done = tick(engine, finished_at)["activity"]
    assert done["status"] == "completed" and done["game"]["frame"] == 48
    tick(engine, finished_at)
    with engine.connect() as connection:
        (receipt,) = (
            connection.execute(
                text("SELECT data FROM events WHERE type = 'room.operation_recorded'")
            )
            .scalars()
            .all()
        )
        assert receipt["activity_id"] == first["activity_id"] and receipt["result"] == done["game"]
        assert (
            connection.execute(text("SELECT count(*) FROM model_budget_requests")).scalar_one() == 0
        )


def test_w3_virtual_device_server_and_cat_actions_preserve_distinct_evidence(database):
    _, engine, _, _ = database
    noon = START + timedelta(hours=3)
    prepare_leisure(engine, noon)
    for kind, offset in (
        ("assemble_model", 0),
        ("use_phone", 20),
        ("use_computer", 30),
        ("maintain_server", 41),
        ("maintain_server", 51),
    ):
        with engine.begin() as connection:
            room = Room.load(
                RuntimeTransaction(connection, FIXTURE_CHARACTER, noon + timedelta(minutes=offset))
            )
            assert room.start(kind, f"local-{offset}")
            (activity,) = room.activities("primary")
            room.save()
        tick(engine, activity["due_at"])
    objects = snapshot(engine)["objects"]
    assert objects["model_kit"] == ["整理板件"]
    assert snapshot(engine)["inventory"]["model_kits"] == 0
    assert objects["phone"]["application"] == "notebook"
    assert objects["computer"]["read_revision"] == 5
    assert objects["virtual_server"] == {"health": "healthy", "checks": 2, "repairs": 1}
    assert objects["cat"] is None

    later = noon + timedelta(hours=2)
    with engine.begin() as connection:
        room = Room.load(RuntimeTransaction(connection, FIXTURE_CHARACTER, later))
        room.objects["cat"] = {"hunger": 78, "play_need": 40}
        room.save()
    assert tick(engine, later, cat_enabled=True)["activity"]["kind"] == "feed_cat"
    tick(engine, later + timedelta(minutes=3), cat_enabled=True)
    assert snapshot(engine)["inventory"]["cat_food"] == 7
    assert snapshot(engine)["objects"]["cat"]["hunger"] < 40
    with engine.connect() as connection:
        results = (
            connection.execute(
                text(
                    "SELECT data FROM events WHERE type='room.operation_recorded' ORDER BY sequence"
                )
            )
            .scalars()
            .all()
        )
    assert [event["result"]["action"] for event in results if event["phase"] == "opened"] == [
        "open",
        "open",
    ]
    repairs = [
        event["result"]["repair_attempted"]
        for event in results
        if event["activity_kind"] == "maintain_server"
    ]
    assert repairs == [True, False]
    assert all(event["environment"] == "virtual_room" for event in results)
