"""把卧室的光线、设备与机位绑定到同一份角色投影。"""

from datetime import datetime
from zoneinfo import ZoneInfo

from digital_life.contracts import BASELINE

SCHEDULE = BASELINE["scene_plugin"]["bedroom"]["period_start_minutes"]
BRIGHTEST = BASELINE["scene_plugin"]["bedroom"]["brightest_minutes"]
BEDROOM_ANCHORS = {
    "center": {"x": 51, "y": 81},
    "desk": {"x": 28, "y": 64},
    "counter": {"x": 25, "y": 65},
    "rest": {"x": 76, "y": 53},
}
BEDROOM_SCALE = 23
COMPUTER_ACTIVITIES = {"use_computer", "game", "maintain_server"}
DESK_ACTIVITIES = COMPUTER_ACTIVITIES | {
    "draft",
    "read",
    "craft",
    "assemble_model",
    "eat_meal",
    "eat_noodles",
    "drink_water",
    "drink_tea",
    "drink_coffee",
    "drink_milk",
}
COUNTER_ACTIVITIES = {
    "boil_water",
    "prepare_noodles",
    "brew_tea",
    "cook",
    "grind_coffee",
    "brew_coffee",
}


def _daylight(minute: int) -> tuple[str, int]:
    # 十五分钟一档，午前逐步提亮，午后持续明亮，傍晚随太阳下沉变暗。
    dawn, day, dusk, night = (SCHEDULE[key] for key in ("dawn", "day", "dusk", "night"))
    brightest_start, brightest_end = BRIGHTEST["start"], BRIGHTEST["end"]
    quarter = minute // 15 * 15
    if dawn <= minute < day:
        return "dawn", 84 + (quarter - dawn) * 10 // (day - dawn)
    if day <= minute < dusk:
        if minute < brightest_start:
            return "day", 88 + (quarter - day) * 12 // (brightest_start - day)
        if minute < brightest_end:
            return "day", 100
        return "day", 100 - (quarter - brightest_end) * 8 // (dusk - brightest_end)
    if dusk <= minute < night:
        return "dusk", 98 - (quarter - dusk) * 18 // (night - dusk)
    return "night", 100


def bedroom_view(life: dict, activity: dict) -> dict:
    local = datetime.fromisoformat(life["world_time"]).astimezone(ZoneInfo(life["world_timezone"]))
    period, brightness = _daylight(local.hour * 60 + local.minute)
    kind = activity.get("kind") if activity.get("status") == "running" else None
    asleep = life["sleep_phase"] != "awake" or kind in ("short_rest", "care_rest")
    active = life["runtime_status"] == "running" and not asleep

    anchor, camera, pose = "center", "full", "activity"
    if asleep or kind in ("use_phone", "consult_clinic"):
        anchor, camera = "rest", "bed"
        pose = "bed_sleep" if asleep else "bed_phone"
    elif kind in ("wash_up", "shower", "wipe_down"):
        camera = "washroom"
    elif kind in DESK_ACTIVITIES:
        anchor, camera = "desk", "desk"
    elif kind in COUNTER_ACTIVITIES:
        anchor, camera = "counter", "desk"

    return {
        "period": period,
        "brightness": brightness,
        "lamp_on": active and period == "night",
        "computer_on": active and kind in COMPUTER_ACTIVITIES,
        "anchor": anchor,
        "camera": camera,
        "pose": pose,
    }
