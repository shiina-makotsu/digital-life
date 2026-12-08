"""内置场景插件。将角色活动映射到可替换和扩展的场景。"""

import base64
from binascii import Error as Base64Error
from datetime import datetime
from hashlib import sha256
from io import BytesIO

from sqlalchemy import text

from digital_life.adapters.storage.presentation import environment_mode
from digital_life.errors import ApplicationError
from digital_life.plugins.bedroom import BEDROOM_ANCHORS, BEDROOM_SCALE, bedroom_view
from digital_life.plugins.presentation import SCENES as SCENES
from digital_life.plugins.scene_objects import BUILTIN_OBJECTS, OBJECTS
from digital_life.plugins.weather import cached_temperature, outfit_for_temperature, sleep_outfit
from digital_life.world.locations import DESKTOP_LOCATION, Locations

SCENE_ID_PATTERN = r"^[a-z0-9][a-z0-9-]{0,39}$"
SCENE_NAMES = {"room": "Makotsu 的卧室", "corridor": "走廊"}
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_BASE64 = 4 * ((MAX_IMAGE_BYTES + 2) // 3)
IMAGE_FORMATS = ("PNG", "JPEG", "WEBP")
DEFAULT_ANCHORS = {
    "center": {"x": 64, "y": 82},
    "desk": {"x": 49, "y": 85},
    "counter": {"x": 77, "y": 83},
    "rest": {"x": 61, "y": 85},
}


def scene_enabled(connection, character: str) -> bool:
    return environment_mode(connection, character) == "scenes"


def preferences(connection, character: str) -> dict:
    row = (
        connection.execute(
            text("""
        SELECT selection, revision FROM scene_preferences WHERE character_id=:character
    """),
            {"character": character},
        )
        .mappings()
        .one_or_none()
    )
    return dict(row) if row is not None else {"selection": "auto", "revision": 1}


def configuration(connection, character: str) -> dict:
    current = preferences(connection, character)
    imported = {
        row["scene_id"]: row
        for row in connection.execute(
            text("""
            SELECT scene_id, name, digest, width, height, anchors, sprite_scale, objects, recognition
            FROM scene_imports WHERE character_id=:character ORDER BY scene_id
        """),
            {"character": character},
        ).mappings()
    }
    slots = {}
    for scene_id in dict.fromkeys([*SCENE_NAMES, *imported]):
        material = imported.get(scene_id)
        bedroom = scene_id == "room" and material is None
        slots[scene_id] = {
            "scene_id": scene_id,
            "name": material["name"] if material is not None else SCENE_NAMES[scene_id],
            "asset": {key: material[key] for key in ("digest", "width", "height")}
            if material is not None
            else None,
            "anchors": material["anchors"]
            if material is not None
            else (BEDROOM_ANCHORS if bedroom else DEFAULT_ANCHORS),
            "sprite_scale": material["sprite_scale"]
            if material is not None
            else (BEDROOM_SCALE if bedroom else 34),
            "objects": material["objects"] if material is not None else BUILTIN_OBJECTS[scene_id],
            "recognition": material["recognition"] if material is not None else "preset",
        }
    return {**current, "slots": slots, "object_types": OBJECTS}


def _locations(mode: str, imported: dict, selection: str) -> Locations | None:
    if mode == "desktop":
        return Locations(
            "desktop",
            {DESKTOP_LOCATION: frozenset({"computer", "desk"})},
            DESKTOP_LOCATION,
            {DESKTOP_LOCATION: "电脑"},
        )
    if mode != "scenes":
        return None
    # 显式选择的地点优先，其他活动先看用户导入的地点，再回到内置地点。
    ranks = [selection, *imported, *SCENE_NAMES]
    inventories = {
        key: frozenset(imported[key]["objects"] if key in imported else BUILTIN_OBJECTS[key])
        for key in dict.fromkeys(ranks)
        if key in imported or key in SCENE_NAMES
    }
    preferred = selection if selection in inventories else "room"
    names = {
        key: imported[key]["name"] if key in imported else SCENE_NAMES[key] for key in inventories
    }
    return Locations("scenes", inventories, preferred, names)


def read_locations(connection, character: str) -> Locations | None:
    mode = environment_mode(connection, character)
    if mode != "scenes":
        return _locations(mode, {}, "auto")
    imported = {
        row["scene_id"]: row
        for row in connection.execute(
            text(
                "SELECT scene_id, name, objects FROM scene_imports WHERE character_id=:character ORDER BY scene_id"
            ),
            {"character": character},
        ).mappings()
    }
    return _locations(mode, imported, preferences(connection, character)["selection"])


def scene_view(connection, character: str, life: dict, *, enabled: bool = True) -> dict:
    mode = environment_mode(connection, character) if enabled else "none"
    places = _locations(mode, {}, "auto")
    slots = {}
    if mode == "scenes":
        config = configuration(connection, character)
        slots = config["slots"]
        imported = {key: slot for key, slot in slots.items() if slot["asset"] is not None}
        places = _locations(mode, imported, config["selection"])

    def current_location(activity: dict) -> bool:
        location = activity.get("location_id")
        if places is None:
            return location is None
        if location is None:
            return places.choose(activity["kind"]) is not None
        return places.supports(location, activity["kind"])

    # 切换插件或编辑物品后，旧地点的活动从当前视图隐去。下一次运行事务释放其资源，
    # 已提交的活动与操作回执仍保留原来的地点。
    activity = life["primary_activity"]
    if activity and not current_location(activity):
        activity = None
    view = {
        "environment": mode,
        "scene": None,
        "primary_activity": activity,
        "background_activities": [
            item for item in life["background_activities"] if current_location(item)
        ],
    }
    if mode == "desktop":
        observed = datetime.fromisoformat(life.get("observed_at", life["world_time"]))
        temperature = cached_temperature(connection, character, observed)
        view["sleep_outfit"] = outfit_for_temperature(temperature)
        if temperature is not None:
            view["desktop_temperature_c"] = temperature
    if mode != "scenes":
        return view

    activity = activity or {}
    location = activity.get("location_id")
    selected = places.preferred
    if life["sleep_phase"] != "awake":
        selected = places.choose("sleep")
    elif activity.get("status") in ("running", "completed") and location in slots:
        selected = location
    elif activity.get("status") == "running":
        selected = places.choose(activity["kind"])
    if selected is not None:
        view["scene"] = {"revision": config["revision"], **slots[selected]}
        if selected == "room" and slots[selected]["asset"] is None:
            view["scene"]["bedroom"] = bedroom_view(life, activity)
            observed = datetime.fromisoformat(life.get("observed_at", life["world_time"]))
            view["scene"]["bedroom"]["sleep_outfit"] = sleep_outfit(connection, character, observed)
            if view["scene"]["bedroom"]["pose"] in ("bed_sleep", "bed_phone") and life.get("body"):
                view["body"] = {**life["body"], "posture": "lying"}
    return view


def lock_preferences(connection, character: str, revision: int) -> dict:
    key = {"character": character}
    connection.execute(
        text("""
        INSERT INTO scene_preferences(character_id) VALUES (:character) ON CONFLICT DO NOTHING
    """),
        key,
    )
    row = (
        connection.execute(
            text("""
        SELECT selection, revision FROM scene_preferences WHERE character_id=:character FOR UPDATE
    """),
            key,
        )
        .mappings()
        .one()
    )
    if row["revision"] != revision:
        raise ApplicationError(409, "scene_settings_changed")
    return dict(row)


def prepare_image(encoded: str) -> dict:
    """限制大小与像素数，并从完整解码的图像重新编码。"""
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        raw = base64.b64decode(encoded, validate=True)
    except (Base64Error, ValueError):
        raise ApplicationError(422, "invalid_scene_image") from None
    if len(raw) > MAX_IMAGE_BYTES:
        raise ApplicationError(413, "scene_image_too_large")
    try:
        with Image.open(BytesIO(raw), formats=IMAGE_FORMATS) as image:
            if min(image.size) < 32 or max(image.size) > 4096:
                raise ApplicationError(422, "scene_image_dimensions")
            if getattr(image, "n_frames", 1) != 1:
                raise ApplicationError(422, "invalid_scene_image")
            prepared = ImageOps.exif_transpose(image).convert("RGB")
            prepared.info.clear()
            prepared.thumbnail((2560, 2560))
            output = BytesIO()
            prepared.save(output, "WEBP", quality=88)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        raise ApplicationError(422, "invalid_scene_image") from None
    data = output.getvalue()
    if len(data) > MAX_IMAGE_BYTES:
        raise ApplicationError(413, "scene_image_too_large")
    return {
        "digest": sha256(data).hexdigest(),
        "width": prepared.width,
        "height": prepared.height,
        "image": data,
    }
