"""活动只依赖地点提供的物品能力，核心无需读取背景图片。"""

from dataclasses import dataclass, field
from typing import Literal

DESKTOP_LOCATION = "@desktop"
Space = Literal["desktop", "scenes", "none"]

# 元组中的每一组是可替代的能力组合，一组内的物品须同时具备。
REQUIREMENTS = {
    "sleep": ({"bed"},),
    "draft": ({"desk"}, {"computer"}),
    "write_diary": ({"desk"}, {"table"}, {"computer"}),
    "read_diary": ({"desk"}, {"table"}, {"chair"}, {"bed"}),
    "boil_water": ({"kettle"},),
    "prepare_noodles": ({"kettle"}, {"stove"}),
    "eat_noodles": ({"table"},),
    "brew_tea": ({"kettle"},),
    "drink_tea": ({"table"}, {"chair"}),
    "drink_water": ({"water_cup", "desk"}, {"water_cup", "table"}),
    "drink_milk": ({"water_cup", "kettle"}, {"water_cup", "stove"}),
    "read": ({"books"},),
    "clean": ({"desk"}, {"table"}),
    "craft": ({"desk"},),
    "use_phone": ({"phone"},),
    "use_computer": ({"computer"},),
    "bathroom": ({"toilet"},),
    "wash_up": ({"sink"},),
    "shower": ({"shower"},),
    "wipe_down": ({"sink"},),
    "short_rest": ({"bed"}, {"chair"}, {"desk"}),
    "care_rest": ({"bed"}, {"chair"}, {"desk"}),
    "take_remedy": ({"water_cup"},),
    "consult_clinic": ({"phone"},),
    "cook": ({"stove"},),
    "order_food": ({"table"}, {"phone"}),
    "eat_meal": ({"table"},),
    "assemble_model": ({"desk"},),
    "maintain_server": ({"computer"},),
    "feed_cat": ({"cat", "cat_bowl"},),
    "play_with_cat": ({"cat"},),
    "clean_litter": ({"cat", "cat_litter_box"},),
    "game": ({"computer"},),
    "grind_coffee": ({"coffee_machine"},),
    "brew_coffee": ({"coffee_machine"},),
    "drink_coffee": ({"coffee_machine"},),
}
COFFEE_ACTIVITIES = {"grind_coffee", "brew_coffee", "drink_coffee"}


@dataclass(frozen=True)
class Locations:
    mode: Space
    inventories: dict[str, frozenset[str]]
    preferred: str = "room"
    names: dict[str, str] = field(default_factory=dict)

    def supports(self, location_id: str, kind: str) -> bool:
        stock = self.inventories.get(location_id)
        if stock is None:
            return False
        if self.mode == "desktop" and location_id == DESKTOP_LOCATION:
            # 桌宠可以在自己的动画中使用虚拟家具和用品。
            return True
        if "gaming_chair" in stock:
            stock = stock | {"chair"}
        requirements = REQUIREMENTS.get(kind)
        return requirements is None or any(items <= stock for items in requirements)

    def choose(self, kind: str, required_location: str | None = None) -> str | None:
        if required_location is not None:
            return required_location if self.supports(required_location, kind) else None
        if kind == "walk" and self.mode == "scenes" and self.supports("corridor", kind):
            return "corridor"
        return next((place for place in self.inventories if self.supports(place, kind)), None)
