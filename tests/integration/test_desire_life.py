from datetime import timedelta

import pytest
from conftest import START
from sqlalchemy import text

from digital_life.adapters.storage.personas import write_persona
from digital_life.cognition.motivation import Motivation, goal_projection, read_motivation
from digital_life.config import FIXTURE_CHARACTER
from digital_life.contracts import accepts_schema
from digital_life.cursors import CursorCodec, CursorScope
from digital_life.entrypoints.seed import seed_fixture
from digital_life.runtime.life import advance_life
from digital_life.runtime.store import RuntimeTransaction, json_value
from digital_life.runtime.worker import RuntimeWorker
from digital_life.world.projection import read_life_page
from digital_life.world.room import Room

CHARACTER = FIXTURE_CHARACTER


def configure(
    engine, *, interests="", boundaries="", body=None, inventory=None, drives=None, desktop=False
):
    with engine.begin() as connection:
        if desktop:
            seed_fixture(connection, default_desktop_pet=True)
        tx = RuntimeTransaction(connection, CHARACTER, START)
        tx.sleep("awake")
        write_persona(
            connection,
            CHARACTER,
            "profile",
            {"name": "Makotsu", "interests": interests, "boundaries": boundaries},
            START,
            portrait=None,
            replace_portrait=False,
        )
        room = Room.load(tx)
        room.body.update(body or {})
        room.inventory.update(inventory or {})
        room.save()
        if drives:
            motivation = Motivation(tx, None)
            for drive, value in drives.items():
                motivation.drives[drive]["baseline"] = value
            motivation.save()


def tick(engine, when):
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, CHARACTER, when)
        advance_life(tx, strategy="desire")
        return tx.state["activity"]


def load(engine):
    with engine.begin() as connection:
        state = read_motivation(connection, CHARACTER)
        room = connection.execute(text("SELECT * FROM room_states")).mappings().one()
        return state, room


@pytest.mark.parametrize("drive,expected", [("comfort", "drink_milk"), ("curiosity", "read")])
def test_same_persona_can_choose_comfort_or_curiosity(database, drive, expected):
    _, engine, _, settings = database
    baseline = {name: 24 for name in ("comfort", "curiosity", "creation")}
    baseline[drive] = 86
    configure(engine, interests="喜欢热牛奶，不喜欢咖啡", drives=baseline)
    started = tick(engine, START)
    assert started["kind"] == expected
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, CHARACTER, START)
        life = read_life_page(
            connection,
            CHARACTER,
            tx.state,
            scope=CursorScope("fixture-owner", CHARACTER, 1),
            codec=CursorCodec(settings.cursor_key),
            now=START,
            cursor=None,
            limit=30,
        )
        assert life["goal"]["status"] == "running"
        assert any(item["type"] == "life.goal_changed" for item in life["events"])
        assert accepts_schema("LifeProjection", life)


@pytest.mark.parametrize(
    "text_value,inventory,boundaries,expected",
    [
        ("不喜欢咖啡喜欢热牛奶", {}, "", "drink_milk"),
        ("喜欢咖啡，不喜欢牛奶", {}, "", "grind_coffee"),
        ("不喜欢咖啡喜欢热牛奶", {}, "本次必须喝咖啡", "grind_coffee"),
        ("不喜欢咖啡喜欢热牛奶", {"milk": 0}, "", "drink_water"),
        ("不喜欢咖啡喜欢热牛奶", {"milk": 0, "drinking_water": 0}, "", "grind_coffee"),
        ("不喜欢咖啡喜欢热牛奶", {"milk": 0, "drinking_water": 0}, "禁止喝咖啡", "draft"),
    ],
)
def test_persona_can_prefer_avoid_or_prohibit_a_drink(
    database,
    text_value,
    inventory,
    boundaries,
    expected,
):
    _, engine, _, _ = database
    configure(
        engine,
        interests=text_value,
        boundaries=boundaries,
        inventory=inventory,
        body={"thirst": 55},
        desktop=True,
    )
    assert tick(engine, START)["kind"] == expected
    state, _ = load(engine)
    assert state["persona_revision"] == 1
    if expected == "grind_coffee" and inventory:
        assert state["goals"]["coffee"]["source"] == "only_available_drink"


def test_missing_beans_preserve_coffee_goal_and_water_settles_once(database):
    _, engine, _, _ = database
    configure(
        engine,
        interests="喜欢咖啡，不喜欢牛奶",
        inventory={"coffee_beans": 0},
        body={"thirst": 55},
        desktop=True,
    )
    assert tick(engine, START)["kind"] == "drink_water"
    end = START + timedelta(minutes=2)
    tick(engine, end)
    tick(engine, end)
    state, room = load(engine)
    coffee = state["goals"]["coffee"]
    assert coffee["status"] == "waiting" and coffee["requirements"] == ["咖啡豆"]
    assert len(room["objects"]["drinks"]) == 1
    assert room["inventory"]["drinking_water"] == 11 and room["body"]["thirst"] == 7


def test_hygiene_progresses_and_shower_relief_is_durable(database):
    _, engine, _, _ = database
    configure(engine, body={"cleanliness": 62})
    when = START + timedelta(hours=1)
    assert tick(engine, when)["kind"] == "shower"
    assert load(engine)[1]["body"]["hygiene_discomfort"] >= 18
    end = when + timedelta(minutes=12)
    tick(engine, end)
    state, room = load(engine)
    tick(engine, end)
    assert state["goals"]["hygiene"]["status"] == "completed"
    assert room["body"]["cleanliness"] == 100 and room["body"]["hygiene_discomfort"] == 0
    assert room["objects"]["last_shower_at"] is not None
    assert load(engine)[0]["experiences"]["shower"]["count"] == 1


def test_persistent_pain_escalates_to_the_simulated_clinic(database):
    _, engine, _, _ = database
    configure(engine, drives={"creation": 90, "curiosity": 20, "comfort": 20})
    draft = tick(engine, START)
    assert draft["kind"] == "draft"
    after = START + timedelta(minutes=2)
    with engine.begin() as connection:
        tx = RuntimeTransaction(connection, CHARACTER, after)
        room = Room.load(tx)
        room.set_pain(60)
        room.save()
    tick(engine, START + timedelta(minutes=8))
    assert tick(engine, START + timedelta(minutes=9))["kind"] == "take_remedy"
    tick(engine, START + timedelta(minutes=12))
    state, room = load(engine)
    assert state["goals"]["care"]["status"] == "waiting" and room["body"]["pain"] == 36
    assert room["inventory"]["simulated_remedies"] == 1
    assert tick(engine, START + timedelta(hours=2))["kind"] == "consult_clinic"
    tick(engine, START + timedelta(hours=2, minutes=20))
    state, room = load(engine)
    assert state["goals"]["care"]["status"] == "completed"
    assert room["body"]["pain"] == 0


def test_overnight_worker_restart_preserves_goal_work_and_receipts(database):
    _, engine, _, _ = database
    configure(engine, body={"energy": 40}, drives={"creation": 90, "curiosity": 18, "comfort": 18})
    bedtime = START + timedelta(hours=13, minutes=57)
    with engine.begin() as connection:
        room = Room.load(RuntimeTransaction(connection, CHARACTER, bedtime))
        room.last_meter_at = bedtime
        room.save()
    worker = RuntimeWorker(
        engine,
        CHARACTER,
        lease_time=timedelta(minutes=12),
        advance=lambda tx: advance_life(tx, strategy="desire"),
    )
    lease = worker.acquire(bedtime)
    assert lease and worker.tick(lease, bedtime)
    initial, _ = load(engine)
    assert initial["focus"] == "draft"
    goal_id = initial["goals"]["draft"]["id"]
    stopping = bedtime + timedelta(minutes=3)
    assert worker.tick(lease, stopping)
    worker.release(lease, stopping)
    morning = bedtime + timedelta(hours=8, minutes=3)
    lease = worker.acquire(morning)
    assert lease and worker.tick(lease, morning)
    for minute in range(1, 24):
        assert worker.tick(lease, morning + timedelta(minutes=minute))
    state, room = load(engine)
    assert len(room["project"]["checkpoints"]) >= 1
    assert state["goals"]["draft"]["id"] == goal_id
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM inbox")).scalar_one() == 0
        assert (
            connection.execute(text("SELECT count(*) FROM model_budget_requests")).scalar_one() == 0
        )
        activity_id = room["project"]["checkpoints"][0]["activity_id"]
        receipts = (
            connection.execute(
                text("""
            SELECT data->>'result' FROM events WHERE type='room.action_result'
                AND data->>'activity_id'=:activity ORDER BY sequence
        """),
                {"activity": activity_id},
            )
            .scalars()
            .all()
        )
        assert receipts == ["started", "paused", "resumed", "completed"]
        assert (
            connection.execute(
                text("""
            SELECT count(*) FROM sleep_settlements WHERE ended_at>started_at
        """)
            ).scalar_one()
            == 1
        )
        assert goal_projection(connection, CHARACTER) is not None


def test_two_virtual_days_progress_without_inbound_or_model_calls(database):
    _, engine, _, _ = database
    configure(engine, interests="喜欢热牛奶、读书、写作，不喜欢咖啡")
    worker = RuntimeWorker(
        engine,
        CHARACTER,
        lease_time=timedelta(minutes=12),
        advance=lambda tx: advance_life(tx, strategy="desire"),
    )
    lease = worker.acquire(START)
    assert lease
    for minute in range(0, 48 * 60 + 1, 10):
        now = START + timedelta(minutes=minute)
        if minute == 14 * 60 + 10:
            worker.release(lease, now)
            lease = worker.acquire(now)
            assert lease
        assert worker.tick(lease, now)
    state, room = load(engine)
    assert len(room["project"]["checkpoints"]) == 5
    assert {"draft", "read", "drink_milk", "shower"} <= state["experiences"].keys()
    assert (
        sum(
            state["experiences"].get(kind, {}).get("count", 0)
            for kind in ("eat_meal", "eat_noodles")
        )
        >= 2
    )
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM inbox")).scalar_one() == 0
        assert (
            connection.execute(text("SELECT count(*) FROM model_budget_requests")).scalar_one() == 0
        )
        assert (
            connection.execute(
                text("""
            SELECT count(*) FROM sleep_settlements WHERE ended_at>started_at
        """)
            ).scalar_one()
            == 2
        )
        duplicates = connection.execute(
            text("""
            SELECT count(*) FROM (
                SELECT data->>'activity_id' FROM events WHERE type='room.action_result'
                    AND data->>'result'='completed' GROUP BY 1 HAVING count(*)>1
            ) AS repeated
        """)
        ).scalar_one()
        assert duplicates == 0


def test_legacy_storage_backfills_only_missing_fields(database):
    _, engine, _, _ = database
    configure(engine, inventory={"coffee_beans": 0, "milk": 0})
    with engine.begin() as connection:
        connection.execute(
            text("""
            UPDATE room_states SET body=body-'pain'-'hygiene_discomfort',
                inventory=inventory-'drinking_water', objects=objects-'last_shower_at',
                project=project || CAST(:project AS jsonb)
        """),
            {"project": json_value({"version": 7})},
        )
        tx = RuntimeTransaction(connection, CHARACTER, START)
        room = Room.load(tx)
        assert room.inventory["coffee_beans"] == room.inventory["milk"] == 0
        assert room.inventory["drinking_water"] > 0 and room.body["pain"] == 0
        assert room.project["version"] == 7 and room.objects["last_shower_at"] is None
        assert connection.execute(text("SELECT body ? 'pain' FROM room_states")).scalar_one()
