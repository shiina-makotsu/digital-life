"""Prepare contact-aligned tween frames from Makotsu's existing walk cycle."""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image

CELL_WIDTH = CELL_HEIGHT = 192
SOLE = (96, 176)
CONTACTS = [
    (165, 210),
    (134.5, 211),
    (129, 211),
    (126.5, 211),
    (162, 206),
    (150.5, 210),
    (125.5, 210),
    (128.5, 210),
]
TRAILING_CONTACTS = {0: (129, 210), 4: (126, 210)}
ORIGINAL_TRAILING_X = {0: 111, 4: 113}
SWING_SHOES = [
    (128, 201),
    (126, 195),
    (139, 190),
    (140, 187),
    (126, 199),
    (119, 197),
    (134, 192),
    (138, 195),
]
LEADING_SHOES = {0: (165, 199), 4: (165, 197)}
SUPPORT_ANKLES = [
    (158, 191),
    (129, 194),
    (123, 195),
    (121, 195),
    (160, 190),
    (145, 194),
    (120, 196),
    (123, 195),
]
TRAILING_ANKLES = {0: (126, 195), 4: (124, 194)}
SOURCE = Path(__file__).resolve().parents[1] / "room" / "assets" / "makotsu" / "makotsu_walk.png"
TWEENS = 4

cv2.setNumThreads(1)
atlas = Image.open(SOURCE).convert("RGBA")
keys = []
source_y, source_x = np.indices((256, 256), dtype=np.float32)
for i in range(len(CONTACTS)):
    col, row = i % 4, i // 4
    key = (
        np.asarray(atlas.crop((col * 256, row * 256, (col + 1) * 256, (row + 1) * 256))).astype(
            np.float32
        )
        / 255
    )
    key[..., :3] *= key[..., 3:4]
    if i in TRAILING_CONTACTS:
        # Match the two shoes in the contact pose to the room's planned
        # 36-pixel stride. Confine the change to the departing lower leg.
        source = ORIGINAL_TRAILING_X[i]
        left = source - 31
        right = CONTACTS[i][0] - 7
        extent = np.clip((source_y - 153) / 31, 0, 1)
        target = source + (TRAILING_CONTACTS[i][0] - source) * extent
        map_x = np.where(
            (source_x >= left) & (source_x <= target),
            left + (source_x - left) * (source - left) / (target - left),
            np.where(
                (source_x > target) & (source_x <= right),
                source + (source_x - target) * (right - source) / (right - target),
                source_x,
            ),
        )
        key = cv2.remap(key, map_x.astype(np.float32), source_y, cv2.INTER_LINEAR)
    keys.append(key)

grid = np.indices((CELL_HEIGHT, CELL_WIDTH), dtype=np.float32)[::-1].transpose(1, 2, 0).copy()
dx, dy = (grid - SOLE).transpose(2, 0, 1)
# Keep the sole of the planted shoe stationary even where the optical
# correspondences are weak, for example the black sole against the floor.
radius = np.sqrt((dx / 13) ** 2 + (dy / 6) ** 2)
foot_weight = np.clip((radius - 0.5) / 1.1, 0.0, 1.0)[..., None].astype(np.float32)
flow_engine = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
flow_engine.setFinestScale(0)
flow_engine.setGradientDescentIterations(32)


def align(frame, contact):
    x, y = np.subtract(SOLE, contact)
    return cv2.warpAffine(frame, np.float32([[1, 0, x], [0, 1, y]]), (CELL_WIDTH, CELL_HEIGHT))


def match_gray(frame):
    colors = frame[..., :3] + (1 - frame[..., 3:4]) * np.array([0.67, 0.57, 0.68])
    return cv2.cvtColor(np.uint8(np.rint(colors * 255)), cv2.COLOR_RGB2GRAY)


def warp(source, flow, fraction, swing, tween_swing, ankle, tween_ankle):
    samples = grid - fraction * flow
    for _ in range(2):
        samples = grid - fraction * cv2.remap(flow, samples, None, cv2.INTER_LINEAR)
    dx, dy = (grid - tween_swing).transpose(2, 0, 1)
    distance = np.hypot(dx / 23, dy / 30)
    shoe = (np.clip((1.15 - distance) / 0.65, 0, 1)[..., None] * foot_weight).astype(np.float32)
    shoe_samples = grid + np.float32(swing - tween_swing)
    samples = samples * (1 - shoe) + shoe_samples * shoe
    # Map the bearing boot by the sole-to-ankle vector. A rigid heel link is
    # more reliable here than dense flow, which can match the crossing leg.
    ox, oy = ankle - SOLE
    tx, ty = tween_ankle - SOLE
    denominator = tx * tx + ty * ty
    real = (ox * tx + oy * ty) / denominator
    imaginary = (oy * tx - ox * ty) / denominator
    sx, sy = (grid - SOLE).transpose(2, 0, 1)
    planted = np.stack(
        (SOLE[0] + real * sx - imaginary * sy, SOLE[1] + imaginary * sx + real * sy), axis=-1
    )
    dx, dy = (grid - ((tween_ankle + SOLE) / 2)).transpose(2, 0, 1)
    boot_weight = np.clip((1.30 - np.hypot(dx / 18, dy / 24)) / 0.6, 0, 1)[..., None]
    samples = np.float32(samples * (1 - boot_weight) + planted * boot_weight)
    return cv2.remap(source, samples, None, cv2.INTER_LINEAR)


def unpremultiply(frame):
    rgba = frame.copy()
    np.divide(rgba[..., :3], rgba[..., 3:4], out=rgba[..., :3], where=rgba[..., 3:4] > 0.002)
    return Image.fromarray(np.uint8(np.rint(np.clip(rgba, 0, 1) * 255)))


def distance_to_edge(frame):
    mask = np.uint8(frame[..., 3] > 0.5)
    return cv2.distanceTransform(mask, cv2.DIST_L2, 3) - cv2.distanceTransform(
        1 - mask, cv2.DIST_L2, 3
    )


def tween_pair(start, finish, swing_start, swing_end, ankle_start, ankle_end):
    gray_start, gray_finish = map(match_gray, (start, finish))
    forward = flow_engine.calc(gray_start, gray_finish, None) * foot_weight
    backward = flow_engine.calc(gray_finish, gray_start, None) * foot_weight
    yield unpremultiply(start)
    for phase in range(1, TWEENS):
        progress = phase / TWEENS
        swing = swing_start * (1 - progress) + swing_end * progress
        ankle = ankle_start * (1 - progress) + ankle_end * progress
        a = warp(start, forward, progress, swing_start, swing, ankle_start, ankle)
        b = warp(finish, backward, 1 - progress, swing_end, swing, ankle_end, ankle)
        mix = a * (1 - progress) + b * progress
        # Fade occluded contours through their signed edges, rather than
        # exposing both shoes as translucent duplicate silhouettes.
        opacity = np.clip(
            distance_to_edge(a) * (1 - progress) + distance_to_edge(b) * progress + 0.5, 0, 1
        )
        lower = np.clip((grid[..., 1] - 136) / 13, 0, 1)
        opacity = mix[..., 3] * (1 - lower) + opacity * lower
        lower_mask = np.uint8(opacity > 0.5)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(lower_mask)
        # Remove tiny detached occlusion fragments below the coat.
        for label in range(1, count):
            if stats[label, cv2.CC_STAT_TOP] >= 142 and stats[label, cv2.CC_STAT_AREA] < 44:
                opacity[labels == label] = 0
        factor = np.divide(
            opacity, mix[..., 3], out=np.zeros_like(opacity), where=mix[..., 3] > 0.002
        )
        mix *= factor[..., None]
        yield unpremultiply(mix)


def make_room_walk(out):
    target = Image.new("RGBA", (8 * CELL_WIDTH, 4 * CELL_HEIGHT))
    for index, key in enumerate(keys):
        next_index = (index + 1) % len(keys)
        contact_a = CONTACTS[index]
        contact_b = TRAILING_CONTACTS.get(next_index, CONTACTS[next_index])
        swing_a = np.subtract(SWING_SHOES[index], contact_a) + SOLE
        swing_b = (
            np.subtract(LEADING_SHOES.get(next_index, SWING_SHOES[next_index]), contact_b) + SOLE
        )
        ankle_a = np.subtract(SUPPORT_ANKLES[index], contact_a) + SOLE
        ankle_b = (
            np.subtract(TRAILING_ANKLES.get(next_index, SUPPORT_ANKLES[next_index]), contact_b)
            + SOLE
        )
        start = align(key, contact_a)
        finish = align(keys[next_index], contact_b)
        for phase, frame in enumerate(
            tween_pair(start, finish, swing_a, swing_b, ankle_a, ankle_b)
        ):
            frame_no = TWEENS * index + phase
            target.paste(frame, ((frame_no % 8) * CELL_WIDTH, (frame_no // 8) * CELL_HEIGHT))

    target.save(out, "WEBP", quality=91, method=6)
