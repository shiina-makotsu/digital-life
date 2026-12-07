"""读取内置帧，规范化导入动作并生成循环 GIF。"""

import base64
import json
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, ImageSequence

MAX_FRAMES = 96
MAX_TOTAL = 120_000
MAX_FILE = 8 * 1024 * 1024
FRAME_SIZE = (336, 336)
FORMATS = ("GIF", "PNG", "JPEG", "WEBP")
SPRITES = files("digital_life").joinpath("web_scene", "assets", "makotsu")
SOURCE_SPRITES = (
    Path(__file__).resolve().parents[3] / "clients" / "desktop" / "room" / "assets" / "makotsu"
)


@dataclass(frozen=True)
class Motion:
    name: str
    frames: tuple[bytes, ...]
    durations: tuple[int, ...]
    preview: bytes
    revision: int = 0
    hidden: bool = False


def frame_png(picture: Image.Image) -> bytes:
    frame = ImageOps.exif_transpose(picture).convert("RGBA")
    frame.thumbnail(FRAME_SIZE, Image.Resampling.LANCZOS)
    result = BytesIO()
    frame.save(result, "PNG")
    return result.getvalue()


def image_input(data: str, *, animation: bool) -> tuple[tuple[bytes, ...], tuple[int, ...]]:
    header, _, text = data.partition(",")
    if header not in {
        "data:image/gif;base64",
        "data:image/png;base64",
        "data:image/jpeg;base64",
        "data:image/webp;base64",
    }:
        raise ValueError("unsupported image")
    raw = base64.b64decode(text, validate=True)
    if len(raw) > MAX_FILE:
        raise ValueError("image size")
    with Image.open(BytesIO(raw), formats=FORMATS) as picture:
        if (
            max(picture.size) > 4096
            or picture.width * picture.height * picture.n_frames > 80_000_000
        ):
            raise ValueError("sequence dimensions")
        if picture.n_frames > MAX_FRAMES or (not animation and picture.n_frames != 1):
            raise ValueError("frame count")
        frames, durations = [], []
        for frame in ImageSequence.Iterator(picture):
            frames.append(frame_png(frame.copy()))
            durations.append(max(20, int(frame.info.get("duration") or 100)))
    return tuple(frames), tuple(durations)


def retime(durations: tuple[int, ...], total: int | None) -> tuple[int, ...]:
    if not 1 <= len(durations) <= MAX_FRAMES:
        raise ValueError("frame count")
    rounded = tuple(max(20, round(value / 10) * 10) for value in durations)
    if total is None:
        if sum(rounded) > MAX_TOTAL:
            raise ValueError("action duration")
        return rounded
    if not len(durations) * 20 <= total <= MAX_TOTAL:
        raise ValueError("action duration")
    ticks_left = round(total / 10) - len(durations) * 2
    weight = sum(durations)
    shares = [divmod(ticks_left * value, weight) for value in durations]
    allocated = [whole for whole, _ in shares]
    remainder = ticks_left - sum(allocated)
    for index in sorted(range(len(shares)), key=lambda i: shares[i][1], reverse=True)[:remainder]:
        allocated[index] += 1
    return tuple((2 + value) * 10 for value in allocated)


def loop_gif(frames: tuple[bytes, ...], durations: tuple[int, ...]) -> bytes:
    indexed = []
    for data in frames:
        with Image.open(BytesIO(data), formats=("PNG",)) as frame:
            canvas = Image.new("RGBA", FRAME_SIZE)
            canvas.paste(frame, ((canvas.width - frame.width) // 2, canvas.height - frame.height))
        image = canvas.convert("RGB").quantize(colors=255)
        # 余下的一个色号专用于透明背景，避免覆盖其他帧的角色颜色。
        image.paste(255, mask=canvas.getchannel("A").point(lambda alpha: 255 if alpha < 128 else 0))
        indexed.append(image)
    result = BytesIO()
    indexed[0].save(
        result,
        "GIF",
        save_all=True,
        append_images=indexed[1:],
        duration=list(durations),
        loop=0,
        transparency=255,
        disposal=2,
        optimize=False,
    )
    return result.getvalue()


@lru_cache(maxsize=1)
def builtin_clips() -> dict[str, dict]:
    manifest = files("digital_life.api").joinpath("monitor_assets", "makotsu-actions.json")
    return {entry["id"]: entry for entry in json.loads(manifest.read_bytes())}


@lru_cache(maxsize=64)
def builtin_motion(action_id: str) -> Motion | None:
    clip = builtin_clips().get(action_id)
    if not clip:
        return None
    atlas = (SPRITES if SPRITES.is_dir() else SOURCE_SPRITES).joinpath(clip["asset"])
    frames = []
    with Image.open(BytesIO(atlas.read_bytes()), formats=("PNG", "WEBP")) as sheet:
        columns, rows = clip["grid"]
        edges = clip.get("edges", [round(sheet.height * row / rows) for row in range(rows + 1)])
        cells = range(clip["first"], clip["first"] + len(clip["durations"]))
        for cell in reversed(cells) if clip.get("reverse") else cells:
            row, column = divmod(cell, columns)
            start = round(sheet.width * column / columns)
            end = round(sheet.width * (column + 1) / columns)
            frames.append(frame_png(sheet.crop((start, edges[row], end, edges[row + 1]))))
    timings = retime(tuple(clip["durations"]), None)
    return Motion(clip["name"], tuple(frames), timings, loop_gif(tuple(frames), timings))
