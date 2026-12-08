from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class ActivitySpec:
    duration: int
    resources: tuple[str, ...]
    materials: tuple[tuple[str, int], ...] = ()
    lane: str = "primary"


DRAFT_NOTES = (
    "选定记录对象，建立书目与阅读状态字段。",
    "为每天的阅读量设计日期、页数与简要感想字段。",
    "补写零进度、续读和跨日记录的例子。",
    "从昨日样例继续，补写章节进度与待办条目。",
    "核对示例字段并保存最后一版进度记录。",
)

ACTIVITIES = {
    "draft": ActivitySpec(8 * 60, ("desk", "hands")),
    "write_diary": ActivitySpec(4 * 60, ("desk", "hands")),
    "read_diary": ActivitySpec(2 * 60, ("desk",)),
    "boil_water": ActivitySpec(2 * 60, ("kettle",), (("water_units", 1),), lane="background"),
    "prepare_noodles": ActivitySpec(
        3 * 60, ("counter", "hands"), (("hot_water", 1), ("instant_noodles", 1))
    ),
    "eat_noodles": ActivitySpec(5 * 60, ("table", "hands"), (("ready_noodles", 1),)),
    "brew_tea": ActivitySpec(3 * 60, ("counter", "hands"), (("hot_water", 1), ("tea_leaves", 1))),
    "grind_coffee": ActivitySpec(90, ("coffee_machine", "hands"), (("coffee_beans", 1),)),
    "brew_coffee": ActivitySpec(3 * 60, ("coffee_machine", "hands")),
    "drink_coffee": ActivitySpec(4 * 60, ("hands",)),
    "drink_tea": ActivitySpec(4 * 60, ("table", "hands"), (("tea", 1),)),
    "drink_water": ActivitySpec(2 * 60, ("desk", "hands"), (("drinking_water", 1),)),
    "drink_milk": ActivitySpec(4 * 60, ("counter", "hands"), (("milk", 1),)),
    "read": ActivitySpec(12 * 60, ("desk",)),
    "clean": ActivitySpec(6 * 60, ("hands",)),
    "craft": ActivitySpec(12 * 60, ("desk", "hands"), (("craft_kits", 1),)),
    "use_phone": ActivitySpec(5 * 60, ("phone", "hands")),
    "use_computer": ActivitySpec(10 * 60, ("desk", "computer")),
    "walk": ActivitySpec(4 * 60, ("feet",)),
    "bathroom": ActivitySpec(5 * 60, ("bathroom",)),
    "wash_up": ActivitySpec(4 * 60, ("sink", "hands")),
    "shower": ActivitySpec(12 * 60, ("bathroom", "hands")),
    "wipe_down": ActivitySpec(5 * 60, ("sink", "hands")),
    "care_rest": ActivitySpec(15 * 60, ("body",)),
    "take_remedy": ActivitySpec(3 * 60, ("hands",), (("simulated_remedies", 1),)),
    "consult_clinic": ActivitySpec(20 * 60, ("phone", "hands")),
    "stretch": ActivitySpec(3 * 60, ("feet", "hands")),
    "short_rest": ActivitySpec(18 * 60, ("body",)),
    "cook": ActivitySpec(20 * 60, ("stove", "hands"), (("meal_ingredients", 1),)),
    "order_food": ActivitySpec(
        25 * 60, ("delivery_slot",), (("meal_vouchers", 1),), lane="background"
    ),
    "eat_meal": ActivitySpec(10 * 60, ("table", "hands"), (("ready_meals", 1),)),
    "assemble_model": ActivitySpec(14 * 60, ("desk", "hands")),
    "maintain_server": ActivitySpec(9 * 60, ("desk", "computer")),
    "feed_cat": ActivitySpec(3 * 60, ("cat_bowl", "hands"), (("cat_food", 1),)),
    "play_with_cat": ActivitySpec(6 * 60, ("hands", "cat_toy")),
    "clean_litter": ActivitySpec(6 * 60, ("cat_litter_box", "hands"), (("cat_litter", 1),)),
    "game": ActivitySpec(4 * 60, ("desk", "computer", "hands")),
}

LEISURE = frozenset(
    {
        "read",
        "craft",
        "use_phone",
        "use_computer",
        "game",
        "assemble_model",
        "maintain_server",
        "play_with_cat",
    }
)
LEISURE_BY_HOUR = {
    10: "use_phone",
    12: "assemble_model",
    14: "use_computer",
    16: "craft",
    18: "game",
    20: "maintain_server",
    22: "read",
}
MODEL_KIT_STEPS = ("整理板件", "修整零件", "试装骨架", "完成组装")
DAILY_ROUTINES = {
    "wash_up": "虚拟盥洗台使用完毕",
    "stretch": "已完成一组拉伸",
    "short_rest": "已结束午间小憩",
}
NIGHT_BATHROOM_PREFIX = "bathroom:night:"
WAKE_HOUR = 7

NOODLE_PRODUCTS = {
    product_id: {
        "id": product_id,
        "name": name,
        "package": package,
        "drain": drain,
        "sachet": sachet,
    }
    for product_id, name, package, drain, sachet in (
        ("master-kong-pickled-mustard", "康师傅老坛酸菜牛肉面", "bag", False, True),
        ("indomie-mi-goreng", "Indomie 原味捞面", "bag", True, True),
        ("nissin-demae-sesame", "日清出前一丁麻油风味", "bag", False, True),
        ("nissin-cup-seafood", "日清合味道海鲜风味", "cup", False, False),
        ("unif-tang-tonkotsu", "统一汤达人日式豚骨拉面", "bowl", False, True),
        ("unif-tomato-beef", "统一茄皇阳光番茄牛肉面", "bowl", False, True),
        ("jinmailang-braised-beef", "今麦郎一桶半红烧牛肉面", "bowl", False, True),
        ("nissin-ufo-beef", "日清 U.F.O. 飞碟炒面铁板牛肉风味", "tray", True, True),
    )
}
NOODLE_STOCK = tuple(NOODLE_PRODUCTS)


INITIAL_INVENTORY = {
    "instant_noodles": len(NOODLE_STOCK),
    "water_units": len(NOODLE_STOCK) + 2,
    "drinking_water": 12,
    "coffee_beans": 4,
    "milk": 4,
    "simulated_remedies": 2,
    "hot_water": 0,
    "ready_noodles": 0,
    "tea_leaves": 1,
    "tea": 0,
    "craft_kits": 2,
    "model_kits": 1,
    "meal_ingredients": 1,
    "meal_vouchers": 1,
    "ready_meals": 0,
    "cat_food": 8,
    "cat_litter": 4,
}

INITIAL_BODY = {
    "hunger": 28,
    "energy": 85,
    "bathroom_need": 0,
    "thirst": 18,
    "cleanliness": 100,
    "hygiene_discomfort": 0,
    "pain": 0,
}
INITIAL_PROJECT = {
    "id": "test-project-1",
    "title": "制作书籍进度记录",
    "version": 1,
    "checkpoints": [],
}
INITIAL_OBJECTS = {
    "noodles": {"unopened": list(NOODLE_STOCK), "prepared": [], "activities": {}},
    "walk_day": None,
    "coffee": None,
    "read_page": 1,
    "room_tidy": False,
    "craft_steps": 0,
    "meal_day": None,
    "clean_day": None,
    "tea_day": None,
    "leisure_slot": None,
    "phone": None,
    "computer": None,
    "game": None,
    "model_kit": None,
    "virtual_server": None,
    "cat": None,
    "daily_routines": None,
    "last_water_day": None,
    "last_bedtime_water_day": None,
    "drinks": (),
    "last_bathroom_at": None,
    "last_shower_at": None,
    "symptom_since": None,
    "last_care": None,
}


def has_materials(inventory: dict, activity: str) -> bool:
    return all(inventory.get(item, 0) >= count for item, count in ACTIVITIES[activity].materials)


def sleep_period(local: datetime) -> bool:
    return local.hour >= 23 or local.hour < WAKE_HOUR


def next_morning(local: datetime) -> datetime:
    morning = local.replace(hour=WAKE_HOUR, minute=0, second=0, microsecond=0)
    return morning if local < morning else morning + timedelta(days=1)


def draft_due(project: dict, day: str) -> bool:
    checkpoints = project["checkpoints"]
    return len(checkpoints) < len(DRAFT_NOTES) and (
        sum(note["day"] == day for note in checkpoints) < 3
    )


def unrestricted(kind: str) -> bool:
    return not kind.endswith("_coffee")


def choose_primary(
    room,
    local: datetime,
    *,
    boiling: bool,
    cat_enabled=False,
    affect=None,
    game_enabled=True,
    allows=unrestricted,
) -> str | None:
    day = local.date().isoformat()
    inventory, body, objects = room.inventory, room.body, room.objects
    if body["bathroom_need"] >= 85 and allows("bathroom"):
        return "bathroom"
    if inventory["ready_noodles"] and allows("eat_noodles"):
        return "eat_noodles"
    if inventory["ready_meals"] and allows("eat_meal"):
        return "eat_meal"
    if inventory["tea"] and allows("drink_tea"):
        return "drink_tea"
    cat = objects.get("cat") if cat_enabled else None
    if cat and cat["hunger"] >= 65 and has_materials(inventory, "feed_cat") and allows("feed_cat"):
        return "feed_cat"
    if (local.hour >= 11 or body["hunger"] >= 65) and objects["meal_day"] != day:
        if has_materials(inventory, "prepare_noodles") and allows("prepare_noodles"):
            return "prepare_noodles"
        if (
            not boiling
            and has_materials(inventory, "cook")
            and allows("cook")
            and (not inventory["instant_noodles"] or not inventory["water_units"])
        ):
            return "cook"

    coffee = objects.get("coffee")
    if coffee and coffee.get("day") == day:
        next_step = {"grounds": "brew_coffee", "cup": "drink_coffee"}.get(coffee.get("stage"))
        if next_step and allows(next_step):
            return next_step
    finished_coffee = coffee and coffee.get("day") == day and coffee.get("stage") == "finished"
    if (
        not finished_coffee
        and 9 <= local.hour < 17
        and allows("grind_coffee")
        and has_materials(inventory, "grind_coffee")
    ):
        return "grind_coffee"

    # 作息只提供时段。先处理当前需求，洗漱和小憩也要有可用的物品。
    routine_days = objects.get("daily_routines") or {}
    hour = local.hour
    if 7 <= hour < 9 and routine_days.get("wash_up") != day and allows("wash_up"):
        return "wash_up"
    if (
        13 <= hour < 15
        and routine_days.get("short_rest") != day
        and (body["energy"] < 35 or (affect and affect.fatigue > 0.76))
        and allows("short_rest")
    ):
        return "short_rest"
    if (
        17 <= hour < 18
        and body["energy"] >= 30
        and routine_days.get("stretch") != day
        and allows("stretch")
    ):
        return "stretch"

    if (
        hour == 22
        and 20 <= local.minute < 56
        and objects["last_bedtime_water_day"] != day
        and allows("drink_water")
    ):
        return "drink_water"
    if draft_due(room.project, day) and allows("draft"):
        return "draft"
    if 15 <= local.hour < 17 and objects.get("last_water_day") != day and allows("drink_water"):
        return "drink_water"
    if objects["clean_day"] != day and local.hour >= 14 and allows("clean"):
        return "clean"
    if (
        local.hour >= 15
        and objects["tea_day"] != day
        and has_materials(inventory, "brew_tea")
        and allows("brew_tea")
    ):
        return "brew_tea"
    if local.hour < 10:
        if (
            local.hour == 9
            and body["energy"] > 35
            and objects.get("walk_day") != day
            and allows("walk")
        ):
            return "walk"
        return None
    slot = f"{day}:{local.hour // 2}"
    if objects["leisure_slot"] == slot:
        return None
    if body["energy"] <= 20 or (affect and (affect.fatigue >= 0.78 or affect.pressure >= 0.75)):
        choices = (
            ("read", "use_phone", "use_computer")
            if local.hour >= 20
            else ("use_phone", "read", "use_computer")
        )
        return next((kind for kind in choices if allows(kind)), None)
    if cat and cat["play_need"] >= 70 and allows("play_with_cat"):
        return "play_with_cat"
    kind = LEISURE_BY_HOUR[local.hour // 2 * 2]
    if kind == "game" and not game_enabled:
        kind = "read"
    if kind == "assemble_model" and (
        (objects.get("model_kit") is None and not inventory.get("model_kits"))
        or len(objects.get("model_kit") or []) == len(MODEL_KIT_STEPS)
    ):
        kind = "craft" if has_materials(inventory, "craft") else "read"
    if kind == "craft" and not has_materials(inventory, "craft"):
        kind = "read"
    choices = (kind, "use_computer", "read", "use_phone")
    return next(
        (
            candidate
            for candidate in choices
            if allows(candidate) and has_materials(inventory, candidate)
        ),
        None,
    )


def choose_background(
    room, local: datetime, *, allows=unrestricted, urgent_meal: bool = False
) -> str | None:
    day = local.date().isoformat()
    inventory, body, objects = room.inventory, room.body, room.objects
    if urgent_meal or ((local.hour >= 11 or body["hunger"] >= 65) and objects["meal_day"] != day):
        if inventory["ready_noodles"] or inventory["ready_meals"] or inventory["hot_water"]:
            return None
        if (
            inventory["instant_noodles"]
            and has_materials(inventory, "boil_water")
            and allows("boil_water")
        ):
            return "boil_water"
        if (
            (not has_materials(inventory, "cook") or not allows("cook"))
            and has_materials(inventory, "order_food")
            and allows("order_food")
        ):
            return "order_food"
    if (
        local.hour >= 15
        and objects["meal_day"] == day
        and objects["tea_day"] != day
        and inventory["tea_leaves"]
        and not inventory["tea"]
        and not inventory["hot_water"]
        and allows("boil_water")
    ):
        return "boil_water"
    return None
