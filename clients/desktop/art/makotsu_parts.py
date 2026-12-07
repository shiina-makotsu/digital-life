"""Register the painted parts to standing and walking skeletons."""

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

SOURCES = Path(__file__).with_name("sources")
LANCZOS = Image.Resampling.LANCZOS
PROFILE_COAT_OPENING = 198
PROFILE_COAT_OVERLAP = 17
PROFILE_COAT_SEAM = (
    (0, 177),
    (198, 181),
    (230, 179),
    (270, 175),
    (320, 169),
    (370, 164),
    (410, 160),
)


def source(name):
    return Image.open(SOURCES / f"makotsu-{name}.webp").convert("RGBA")


def island(image, box):
    part = image.crop(box)
    rgba = np.array(part)
    labels, _ = ndimage.label(rgba[:, :, 3] > 28)
    counts = np.bincount(labels.ravel())
    if len(counts) < 2:
        raise ValueError(f"Missing opaque artwork in {box}")
    counts[0] = 0
    mask = ndimage.binary_dilation(labels == counts.argmax(), iterations=2)
    rgba[~mask] = 0
    result = Image.fromarray(rgba)
    return result.crop(result.getbbox())


def samples(image, x, y):
    pixels = np.asarray(image, dtype=float)
    rgba = np.stack(
        [ndimage.map_coordinates(pixels[:, :, c], [y, x], order=1) for c in range(4)], axis=-1
    )
    return Image.fromarray(np.rint(np.clip(rgba, 0, 255)).astype(np.uint8))


def fit(image, width, height):
    return image.resize((width, height), LANCZOS)


def rear_parts():
    art = source("rear")
    hair = island(art, (193, 50, 712, 884))
    yield "rear_hair", fit(hair, 232, 326), (162, 20)

    coat = island(art, (825, 53, 1348, 995))
    y, x = np.indices((406, 216), dtype=float)
    sy = np.interp(y, (0, 20, 39, 63, 129, 203, 309, 405), (0, 47, 104, 176, 270, 467, 710, 941))
    yield "rear_coat_outer", samples(coat, x * (coat.width - 1) / 215, sy), (171, 130)


def coat_parts():
    art = source("longcoat")
    for view, box, size, anchor in (
        ("stand", (249, 21, 774, 873), (256, 400), (158, 132)),
        ("walk", (1068, 16, 1452, 876), (208, 411), (205, 128)),
    ):
        coat = fit(island(art, box), *size)
        if view == "walk":
            # Bring the standing collar edge under the neck. The shoulder
            # opening at row 72 and the rest of the coat keep their registration.
            y, x = np.indices((size[1], size[0]), dtype=float)
            top = np.interp(y, (0, 12, 44, 72, 410), (-12, 0, 37, 72, 410))
            coat = samples(coat, x, top)
            # The pale near piping stays on the outer panel. The fabric past
            # this seam hangs behind the trousers and has its own painted edge.
            rows, columns = zip(*PROFILE_COAT_SEAM)
            edge = np.interp(y, rows, columns)
            opening = np.clip((y - PROFILE_COAT_OPENING) / PROFILE_COAT_OVERLAP, 0, 1)
            outside = np.clip(x - edge + 0.5, 0, 1)
            rgba = np.array(coat)
            lining = rgba.copy()
            underlap = np.clip((y - PROFILE_COAT_OPENING) / 3, 0, 1)
            lining[:, :, 3] = np.rint(rgba[:, :, 3] * underlap * np.clip(x - edge + 1.5, 0, 1))
            rgba[:, :, 3] = np.rint(rgba[:, :, 3] * (1 - opening * outside))
            yield "walk_coat_outer", Image.fromarray(rgba), anchor
            yield "walk_coat_lining", Image.fromarray(lining), anchor
            continue
        yield f"{view}_coat_outer", coat, anchor
        liner = Image.new("RGBA", size)
        ImageDraw.Draw(liner).polygon(
            [
                (size[0] * 0.33, 156),
                (size[0] * 0.67, 156),
                (size[0] * 0.82, size[1] - 20),
                (size[0] * 0.18, size[1] - 20),
            ],
            fill="#28252e",
        )
        yield f"{view}_coat_lining", liner, anchor


def trouser_parts():
    art = source("trousers")
    boxes = [(177, 18, 405, 876), (555, 18, 784, 876), (985, 18, 1205, 876), (1379, 18, 1594, 876)]
    pieces = [island(art, box) for box in boxes]
    for index, view in enumerate(("stand", "walk")):
        left, right = pieces[index * 2 : index * 2 + 2]
        for name, part in (("left", left), ("right", right)):
            yield f"{view}_trouser_{name}", fit(part, 64 if index else 58, 249), (0, 0)
        if view == "walk":
            yield "walk_trouser_seat", fit(right.crop((0, 0, right.width, 194)), 62, 48), (319, 290)
            continue
        seat = Image.new("RGBA", (86, 42))
        seat.alpha_composite(fit(left.crop((0, 0, left.width, 180)), 46, 42))
        seat.alpha_composite(fit(right.crop((0, 0, right.width, 180)), 46, 42), (40, 0))
        yield f"{view}_trouser_seat", seat, (240, 290)


def sleeve_parts():
    art = source("sleeves")
    for side, upper_box, fore_box in (
        ("left", (270, 15, 451, 615), (230, 640, 445, 1230)),
        ("right", (801, 15, 978, 615), (804, 640, 1018, 1230)),
    ):
        upper = fit(island(art, upper_box), 48, 111)
        fore = fit(island(art, fore_box), 48, 107)
        sleeve = Image.new("RGBA", (48, 199))
        sleeve.alpha_composite(upper)
        array = np.array(fore)
        array[:19, :, 3] = (array[:19, :, 3] * np.linspace(0, 1, 19)[:, None]).astype(np.uint8)
        sleeve.alpha_composite(Image.fromarray(array), (0, 92))
        yield "sleeve_" + side, sleeve, (0, 0)


def profile_piece(art, points, *, hair_only=False, trim_collar=False):
    """Use the same scale and collar landmark for the face and both hair layers."""
    left, top = map(min, zip(*points))
    right, bottom = map(max, zip(*points))
    part = art.crop((left, top, right + 1, bottom + 1))
    mask = Image.new("L", part.size)
    ImageDraw.Draw(mask).polygon([(x - left, y - top) for x, y in points], fill=255)
    rgba = np.array(part)
    red, green, blue, alpha = rgba.astype(float).transpose(2, 0, 1)
    coverage = np.asarray(mask, dtype=float) / 255
    if hair_only or trim_collar:
        silver = np.clip((blue - red - 2) / 9, 0, 1) * np.clip((green - 54) / 36, 0, 1)
        if trim_collar:
            cutoff = np.arange(part.height)[:, None] + top
            silver = np.where(cutoff <= 257, 1, silver)
        coverage *= silver
    rgba[:, :, 3] = np.rint(alpha * coverage).astype(np.uint8)
    scale = 0.468
    registered = fit(Image.fromarray(rgba), round(part.width * scale), round(part.height * scale))
    return registered, (round(334 + (left - 481) * scale), round(151 + (top - 270) * scale))


def profile_neck(art):
    # Paint under the actual jaw and collar overlap. Sample the skin at the
    # exposed back of the original neck and at the front below the jaw.
    width, height = 38, 32
    y, x = np.indices((height, width), dtype=float)
    warm = np.array(art.getpixel((477, 249))[:3], dtype=float)
    lit = np.array(art.getpixel((538, 246))[:3], dtype=float)
    light = np.clip((x - 3) / 29, 0, 1) * (0.8 - y * 0.010)
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[:, :, :3] = np.rint(warm + (lit - warm) * light[:, :, None]).astype(np.uint8)
    mask = Image.new("L", (width * 4, height * 4))
    outline = [
        (5, 2),
        (17, 0),
        (35, 6),
        (34, 12),
        (29, 18),
        (28, 25),
        (34, 31),
        (3, 31),
        (6, 22),
        (6, 14),
    ]
    ImageDraw.Draw(mask).polygon([(x * 4, y * 4) for x, y in outline], fill=255)
    rgba[:, :, 3] = np.asarray(mask.resize((width, height), LANCZOS))
    return Image.fromarray(rgba)


def profile_parts():
    art = source("walk-parts")
    head, origin = profile_piece(
        art,
        [
            (430, 24),
            (540, 24),
            (578, 42),
            (604, 76),
            (614, 123),
            (615, 180),
            (597, 206),
            (590, 232),
            (566, 256),
            (548, 259),
            (547, 309),
            (496, 318),
            (489, 287),
            (474, 267),
            (456, 265),
            (439, 245),
            (426, 221),
            (417, 191),
            (415, 154),
            (411, 91),
        ],
        trim_collar=True,
    )
    yield "walk_head", head, origin
    yield "walk_neck", profile_neck(art), (319, 132)
    hair, origin = profile_piece(
        art,
        [
            (430, 29),
            (513, 20),
            (502, 67),
            (459, 207),
            (460, 265),
            (431, 324),
            (422, 389),
            (443, 441),
            (412, 579),
            (404, 747),
            (365, 863),
            (307, 908),
            (224, 858),
            (194, 782),
            (230, 679),
            (257, 579),
            (282, 484),
            (296, 431),
            (328, 363),
            (354, 291),
            (381, 215),
            (390, 148),
            (397, 59),
        ],
        hair_only=True,
    )
    yield "walk_long_hair", hair, origin
    for side, box in (("left", (756, 849, 936, 1030)), ("right", (992, 849, 1171, 1030))):
        yield f"walk_boot_{side}", fit(island(art, box), 63, 64), (-23, -64)


def appendages():
    art = source("wings-tail")
    left = island(art, (48, 30, 685, 723))
    right = island(art, (848, 30, 1481, 723))
    yield "stand_wing_left", fit(left, 141, 173), (108, 56)
    yield "stand_wing_right", fit(right, 141, 173), (313, 56)
    yield "walk_wing_left", fit(left, 148, 202), (139, 49)

    # Trace the original centerline to the turned tip. Cross sections follow
    # its normal, so the last few sections retain the painted taper.
    centers = np.array(
        [
            (1281, 777),
            (1235, 774),
            (1172, 778),
            (1116, 778),
            (1064, 784),
            (1015, 798),
            (965, 821),
            (916, 849),
            (857, 874),
            (801, 884),
            (749, 887),
            (693, 879),
            (642, 863),
            (590, 840),
            (539, 824),
            (489, 815),
            (437, 816),
            (391, 828),
            (349, 849),
            (316, 875),
            (291, 907),
            (276, 942),
            (272, 966),
            (272, 975),
        ],
        dtype=float,
    )
    length = np.r_[0, np.cumsum(np.linalg.norm(np.diff(centers, axis=0), axis=1))]
    distance = np.linspace(0, length[-1], 384)
    x, y = (np.interp(distance, length, axis) for axis in centers.T)
    dx, dy = np.gradient(x), np.gradient(y)
    speed = np.hypot(dx, dy)
    across = np.linspace(-58, 58, 64)
    strip = samples(
        art,
        x[:, None] - dy[:, None] / speed[:, None] * across,
        y[:, None] + dx[:, None] / speed[:, None] * across,
    )
    yield "dragon_tail", strip, (0, 0)


def painted_parts():
    yield from coat_parts()
    yield from trouser_parts()
    yield from sleeve_parts()
    yield from profile_parts()
    yield from appendages()
    yield from rear_parts()
