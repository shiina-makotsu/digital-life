"""内置场景插件。将角色活动映射到可替换和扩展的场景。"""

import base64
from binascii import Error as Base64Error
from hashlib import sha256
from io import BytesIO

from sqlalchemy import text

from digital_life.adapters.storage.presentation import read_setting
from digital_life.errors import ApplicationError

SCENES = "builtin.life-scenes"
SCENE_ID_PATTERN = r"^[a-z0-9][a-z0-9-]{0,39}$"
SCENE_NAMES = {"room": "Makotsu 的房间", "corridor": "走廊"}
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
    return read_setting(connection, character, SCENES, default_enabled=True)["enabled"]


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
            SELECT scene_id, name, digest, width, height, anchors, sprite_scale
            FROM scene_imports WHERE character_id=:character ORDER BY scene_id
        """),
            {"character": character},
        ).mappings()
    }
    slots = {}
    for scene_id in dict.fromkeys([*SCENE_NAMES, *imported]):
        material = imported.get(scene_id)
        slots[scene_id] = {
            "scene_id": scene_id,
            "name": material["name"] if material is not None else SCENE_NAMES[scene_id],
            "asset": {key: material[key] for key in ("digest", "width", "height")}
            if material is not None
            else None,
            "anchors": material["anchors"] if material is not None else DEFAULT_ANCHORS,
            "sprite_scale": material["sprite_scale"] if material is not None else 34,
        }
    return {**current, "slots": slots}


def active_scene(connection, character: str, life: dict, *, enabled: bool = True) -> dict | None:
    if not enabled or not scene_enabled(connection, character):
        return None
    config = configuration(connection, character)
    scene_id = config["selection"]
    if scene_id == "auto":
        activity = life["primary_activity"] or {}
        walking = activity.get("kind") == "walk" and activity["status"] == "running"
        scene_id = "corridor" if walking else "room"
    return {
        "revision": config["revision"],
        **config["slots"].get(scene_id, config["slots"]["room"]),
    }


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
