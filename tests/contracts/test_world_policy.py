from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from digital_life.world.locations import DESKTOP_LOCATION, Locations
from digital_life.world.policy import (
    INITIAL_BODY,
    INITIAL_INVENTORY,
    INITIAL_OBJECTS,
    INITIAL_PROJECT,
    choose_background,
    choose_primary,
    has_materials,
    sleep_period,
)

MORNING = datetime(2026, 12, 3, 1, tzinfo=UTC).astimezone(ZoneInfo("Asia/Shanghai"))


def room():
    return SimpleNamespace(
        inventory={**INITIAL_INVENTORY},
        body={**INITIAL_BODY},
        project={**INITIAL_PROJECT, "checkpoints": []},
        objects={**INITIAL_OBJECTS},
    )


def test_desktop_activity_can_bring_its_own_props():
    desktop = Locations("desktop", {DESKTOP_LOCATION: frozenset({"computer", "desk"})})
    scene = Locations("scenes", {"room": frozenset({"computer", "desk"})})
    for activity in ("sleep", "prepare_noodles", "eat_noodles"):
        assert desktop.choose(activity) == DESKTOP_LOCATION
        assert scene.choose(activity) is None
    assert desktop.choose("sleep", "room") is None


def test_room_chooses_project_then_reserves_meal_resources_at_noon():
    state = room()
    assert choose_background(state, MORNING) is None
    assert choose_primary(state, MORNING, boiling=False) == "draft"
    noon = MORNING + timedelta(hours=3)
    assert choose_background(state, noon) == "boil_water"
    assert choose_primary(state, noon, boiling=True) == "draft"
    state.inventory["hot_water"] = 1
    assert choose_background(state, noon) is None
    assert choose_primary(state, noon, boiling=False) == "prepare_noodles"
    state.inventory["instant_noodles"] = 0
    assert not has_materials(state.inventory, "prepare_noodles")
    assert choose_primary(state, noon, boiling=False) == "cook"


def test_local_bedtime_includes_late_night_and_crosses_midnight():
    assert not sleep_period(MORNING)
    assert not sleep_period(MORNING.replace(hour=22))
    assert sleep_period(MORNING.replace(hour=23))
    assert sleep_period(MORNING.replace(hour=6))
    assert not sleep_period(MORNING.replace(hour=7))
