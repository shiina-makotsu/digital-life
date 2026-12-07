"""Generate Makotsu's in-between atlases. Uses Pillow, NumPy and OpenCV offline."""

import json
import math
import subprocess
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from render_room_walk import make_room_walk

ROOM = Path(__file__).resolve().parents[1] / "room"
ASSETS = ROOM / "assets/makotsu"
CELL = 256
COLUMNS = 8
# Rate during interpolation, longest interpolation window (ms), and any
# adjusted beat lengths. A long exposure can hold a meaningful pose.
PROFILES = {
    "idle": (24, 175, [1600, 500, 500, 700, 100, 40, 120, 580]),
    "walk": (36, 110, [110] * 8),
    "bed_sleep": (12, 1100, [1100, 1000, 900, 1000]),
    "bed_phone": (20, 500, None),
    "bed_raise": (24, 530, [530]),
    "bed_sitting": (24, 610, [610]),
    "bed_pushing": (24, 430, [430]),
    "bed_upright": (24, 410, [410]),
    "wash_brush": (36, 500, [500]),
    "wash_rinse": (24, 1750, [1750]),
    "wash_face": (24, 1333, [1333]),
    "wash_dry": (20, 1500, [1500]),
    "bed_desk_computer": (32, 320, None),
    "bed_desk_eating": (24, 490, None),
    "bed_desk_drinking": (24, 570, None),
    "bed_desk_reading": (16, 440, [1450, 810, 560, 750]),
    "bed_desk_writing": (30, 360, None),
    "eating": (24, 380, None),
    "reading": (16, 500, [850, 470, 500, 980]),
    "writing": (30, 220, [250, 230, 250, 350]),
    "crafting": (24, 320, [320, 420, 360, 420]),
    "computer": (32, 220, [210, 250, 230, 250]),
    "pouring": (24, 550, [470, 560, 730, 610]),
    "cooking": (30, 325, [270, 270, 300, 300]),
    "drinking": (24, 490, [400, 650, 780, 550]),
    "sleeping": (12, 1100, [1000, 1050, 950, 1000]),
    "phone": (24, 320, [480, 340, 370, 610]),
    "cleaning": (26, 370, [350, 390, 350, 420]),
    "delivery": (20, 350, [940, 500, 530, 650]),
    "crouched_rest": (16, 360, None),
    "chair_rest": (14, 420, None),
    "prone_rest": (12, 460, None),
    "cross_legged": (14, 400, None),
    "side_seated": (16, 400, None),
    "side_lying": (12, 460, None),
    "leaning": (14, 460, None),
    "stretch": (20, 470, [250, 470, 480, 340]),
    "yawn": (20, 475, [230, 430, 600, 330]),
    "rub_eye": (28, 330, [230, 300, 370, 255]),
    "brush_hair": (24, 340, [190, 290, 330, 290]),
    "nod": (24, 260, [145, 150, 230, 170]),
    "shake_head": (30, 245, [120, 170, 200, 130]),
    "think": (16, 450, [260, 370, 400, 260]),
    "wave": (30, 270, [130, 200, 300, 220]),
    "sit_down": (24, 560, [280, 500, 460, 220]),
    "squat_down": (24, 520, [240, 420, 430, 200]),
    "pick_up": (28, 300, [170, 200, 240, 250]),
    "adjust_coat": (26, 245, [140, 180, 220, 160]),
    "rise_from_chair": (24, 600, [310, 470, 510, 260]),
    "rise_from_squat": (24, 520, [230, 460, 470, 230]),
    "look_around": (20, 450, [200, 530, 560, 240]),
}
BED_START = {
    "bed_raise": "bed_sleep",
    "bed_sitting": "bed_raise",
    "bed_pushing": "bed_sitting",
    "bed_upright": "bed_pushing",
}
# Source-space hand/prop landmarks, then horizontal and vertical excursion (px).
WASH = {
    "wash_brush": (251, 141, 55, 74, 10, 2),
    "wash_rinse": (244, 151, 64, 88, 4, 23),
    "wash_face": (240, 208, 87, 84, 9, 17),
    "wash_dry": (261, 193, 76, 108, 18, 10),
}

node = """
import fs from 'node:fs'; import vm from 'node:vm';
const names = process.argv[1];
const paths = [names + '/room-motion.js', names + '/pet.js'];
const code = paths.map(path => fs.readFileSync(path,'utf8')).join('\\n');
const data = vm.runInNewContext(code + ';({clips:Object.fromEntries(petClips),rigs:roomPoseRig,desk:roomDeskRig,height:roomActorHeight})');
process.stdout.write(JSON.stringify(data));
"""
data = json.loads(subprocess.check_output(["node", "--input-type=module", "-e", node, str(ROOM)]))
assert set(PROFILES) == set(data["clips"])
cv2.setNumThreads(1)
grid = np.indices((CELL, CELL), dtype=np.float32)[::-1].transpose(1, 2, 0).copy()
flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
flow.setFinestScale(0)


@lru_cache
def sheet(asset):
    return Image.open(ASSETS / asset).convert("RGBA")


def frame_data(name, pose, room=False):
    clip = data["clips"][name]
    src = sheet(clip["asset"])
    columns, rows = clip["grid"]
    row, col = divmod(
        clip["first"] + (clip["frames"] - 1 - pose if clip.get("reverse") else pose), columns
    )
    edges = clip.get("edges", [round(src.height * i / rows) for i in range(rows + 1)])
    frame = src.crop(
        (
            round(src.width * col / columns),
            edges[row],
            round(src.width * (col + 1) / columns),
            edges[row + 1],
        )
    )
    w, h = frame.size
    scale = clip["fill"] * CELL / max(w, h)
    left, top = (CELL - w * scale) / 2, 210.5 - clip["anchor"] * h * scale
    rig = data["rigs"].get(name) if room else None
    if room and name.startswith("bed_desk_"):
        rig = data["desk"]
    if rig:
        x, y = rig["contacts"][pose] if "contacts" in rig else rig["contact"]
        scale = data["height"] / rig["stature"]
        left, top = CELL / 2 - x * scale, 210.5 - y * scale
    rgba = np.asarray(frame).astype(np.float32) / 255
    rgba[..., :3] *= rgba[..., 3:4]
    pixels = cv2.warpAffine(rgba, np.float32([[scale, 0, left], [0, scale, top]]), (CELL, CELL))
    return pixels, (left, top, scale, w, h)


def save_rgba(pixels):
    alpha = pixels[..., 3:4]
    rgb = np.divide(pixels[..., :3], alpha, out=np.zeros_like(pixels[..., :3]), where=alpha > 0.002)
    rgba = np.concatenate((rgb, alpha), axis=2)
    return Image.fromarray(np.uint8(np.rint(np.clip(rgba, 0, 1) * 255)))


def gray(pixels):
    # A matte separates black suit edges and pale hair from transparent canvas.
    color = pixels[..., :3] + (1 - pixels[..., 3:4]) * np.array([0.63, 0.52, 0.66])
    return cv2.cvtColor(np.uint8(np.rint(color * 255)), cv2.COLOR_RGB2GRAY)


def map_tween(pixels, field, factor):
    position = grid - field * factor
    # Estimate the inverse field with a short fixed point refinement.
    for _ in range(2):
        position = grid - factor * cv2.remap(field, position, None, cv2.INTER_LINEAR)
    return cv2.remap(pixels, position, None, cv2.INTER_LINEAR)


def edge_distance(pixels):
    mask = np.uint8(pixels[..., 3] > 0.54)
    return cv2.distanceTransform(mask, cv2.DIST_L2, 3) - cv2.distanceTransform(
        1 - mask, cv2.DIST_L2, 3
    )


def blend(a, b, t):
    alpha = np.clip(edge_distance(a) * (1 - t) + edge_distance(b) * t + 0.45, 0, 1)
    mix = a * (1 - t) + b * t
    # Attenuate mismatched edges while preserving the original fine alpha
    # where the two poses agree, including hair strands and bone wings.
    difference = np.abs(a[..., 3] - b[..., 3])
    strength = np.clip(difference * 1.6 - 0.38, 0, 0.85)
    target = mix[..., 3] * (1 - strength) + alpha * strength
    normal = np.divide(target, mix[..., 3], out=np.zeros_like(target), where=mix[..., 3] > 0.002)
    return mix * normal[..., None]


def tween(a, b, phases, curved):
    yield a
    if phases == 1:
        return
    g1, g2 = gray(a), gray(b)
    direct = flow.calc(g1, g2, None)
    inverse = flow.calc(g2, g1, None)
    for index in range(1, phases):
        t = index / phases
        if curved:
            t = t * t * (3 - 2 * t)
        yield blend(map_tween(a, direct, t), map_tween(b, inverse, 1 - t), t)


def segment(durations, slots, ms):
    # Preserve total exposure to the millisecond, even at fractional FPS.
    timings = [round((i + 1) * ms / slots) - round(i * ms / slots) for i in range(slots)]
    durations.extend(timings)


def wash_frames(name, count):
    image, (left, top, scale, _, _) = frame_data(name, 0)
    x, y, rx, ry, ax, ay = WASH[name]
    distance = np.hypot(
        (grid[..., 0] - left - x * scale) / (rx * scale),
        (grid[..., 1] - top - y * scale) / (ry * scale),
    )
    weight = np.clip(1.0 - distance, 0, 1) ** 1.4
    for phase in range(count):
        angle = math.tau * phase / count
        reach = math.sin(angle)
        # Brush in a small ellipse, raise/lower the cup and let the wet
        # hands and the towel take their own slower paths.
        horizontal = reach if name != "wash_rinse" else reach * 0.5
        vertical = (1 - math.cos(angle)) / 2
        offset = np.stack(
            (weight * horizontal * ax * scale, weight * vertical * ay * scale), axis=-1
        )
        yield cv2.remap(image, np.float32(grid + offset), None, cv2.INTER_LINEAR)


def make_clip(name):
    base = data["clips"][name]
    fps, cap, timing = PROFILES[name]
    timing = timing or base.get("frameDurations") or [base["stepMs"]] * base["frames"]
    count = len(timing)
    clip_frames, exposures, key_poses = [], [], []
    if name in WASH:
        slots = round(timing[0] * fps / 1000)
        clip_frames.extend(wash_frames(name, slots))
        segment(exposures, slots, timing[0])
        key_poses.extend([0] * slots)
    elif name in BED_START:
        # These transitions are drawn at the bedroom rig's canonical size.
        current = frame_data(name, 0, True)[0]
        previous = frame_data(BED_START[name], 0, True)[0]
        slots = round(timing[0] * fps / 1000)
        clip_frames.extend(tween(previous, current, slots - 1, True))
        clip_frames.append(current)
        segment(exposures, slots, timing[0])
        key_poses.extend([0] * slots)
    else:
        art = [frame_data(name, j)[0] for j in range(count)]
        for pose, duration in enumerate(timing):
            last = pose == count - 1 and base.get("once")
            window = min(cap, duration)
            slots = 1 if last else max(1, round(window * fps / 1000))
            exposure = duration - window
            if exposure > (1000 / fps) / 2 and slots > 1:
                # Expose the key pose, then move. An extra cell with a duplicate
                # starting pose would add no information, so share its exposure.
                before = len(exposures)
                segment(exposures, slots, window)
                exposures[before] += exposure
            else:
                segment(exposures, slots, duration)
            clip_frames.extend(tween(art[pose], art[(pose + 1) % count], slots, name != "walk"))
            key_poses.extend([pose] * slots)
    assert len(clip_frames) == len(exposures) == len(key_poses)
    assert sum(exposures) == sum(timing)
    rows = math.ceil(len(clip_frames) / COLUMNS)
    atlas = Image.new("RGBA", (COLUMNS * CELL, rows * CELL))
    for index, frame in enumerate(clip_frames):
        atlas.paste(save_rgba(frame), (index % COLUMNS * CELL, index // COLUMNS * CELL))
    asset = f"motion-{name}.webp"
    atlas.save(ASSETS / asset, quality=86, method=4)
    return {
        "asset": asset,
        "grid": [COLUMNS, rows],
        "frameDurations": exposures,
        "poses": key_poses,
        "fps": fps,
        "once": bool(base.get("once") and name not in WASH),
        "roomPlacement": name in BED_START,
        "originalSize": list(frame_data(name, 0)[1][3:]),
    }


def main():
    make_room_walk(ASSETS / "room-walk.webp")
    records = {}
    for name in PROFILES:
        values = make_clip(name)
        records[name] = values
        print(
            name,
            values["fps"],
            len(values["poses"]),
            (ASSETS / values["asset"]).stat().st_size,
            flush=True,
        )
    records["room_walk"] = {
        "asset": "room-walk.webp",
        "grid": [8, 4],
        "fps": 1000 * 16 / 440,
        "frameDurations": [28, 27] * 16,
    }
    # This JSON-compatible binding is shared by the offline desktop renderer
    # and the built-in GIF generation on the server.
    statements = ",\n".join(
        f"  {json.dumps(key)}: {json.dumps(value, separators=(',', ':'))}"
        for key, value in records.items()
    )
    (ROOM / "motion-frames.js").write_text(
        "// Generated from Makotsu's source key poses.\nconst smoothPetClips = {\n"
        + statements
        + "\n}\n",
        encoding="utf8",
    )


if __name__ == "__main__":
    main()
