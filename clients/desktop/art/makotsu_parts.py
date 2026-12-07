"""Register the painted parts to standing and walking skeletons."""

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

SOURCES = Path(__file__).with_name("sources")
LANCZOS = Image.Resampling.LANCZOS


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
    rgba = np.stack([ndimage.map_coordinates(pixels[:, :, c], [y, x], order=1)
                     for c in range(4)], axis=-1)
    return Image.fromarray(np.rint(np.clip(rgba, 0, 255)).astype(np.uint8))


def crop_shape(image, points):
    mask = Image.new("L", image.size)
    ImageDraw.Draw(mask).polygon(points, fill=255)
    result = image.copy()
    result.putalpha(Image.fromarray(np.minimum(np.asarray(mask), np.asarray(image.getchannel("A")))))
    return result.crop(result.getbbox())


def fit(image, width, height):
    return image.resize((width, height), LANCZOS)


def rear_parts():
    art = source("rear")
    hair = island(art, (193, 50, 712, 884))
    yield "rear_hair", fit(hair, 232, 326), (162, 20)

    coat = island(art, (825, 53, 1348, 995))
    y, x = np.indices((406, 216), dtype=float)
    sy = np.interp(y, (0, 20, 39, 63, 129, 203, 309, 405),
                   (0, 47, 104, 176, 270, 467, 710, 941))
    yield "rear_coat_outer", samples(coat, x * (coat.width - 1) / 215, sy), (171, 130)


def coat_parts():
    art = source("longcoat")
    for view, box, size, anchor in (
        ("stand", (249, 21, 774, 873), (256, 400), (158, 132)),
        ("walk", (1068, 16, 1452, 876), (208, 411), (205, 128)),
    ):
        coat = fit(island(art, box), *size)
        yield f"{view}_coat_outer", coat, anchor
        liner = Image.new("RGBA", size)
        ImageDraw.Draw(liner).polygon([(size[0] * .33, 156), (size[0] * .67, 156),
            (size[0] * .82, size[1] - 20), (size[0] * .18, size[1] - 20)], fill="#28252e")
        yield f"{view}_coat_lining", liner, anchor


def trouser_parts():
    art = source("trousers")
    boxes = [(177, 18, 405, 876), (555, 18, 784, 876),
             (985, 18, 1205, 876), (1379, 18, 1594, 876)]
    pieces = [island(art, box) for box in boxes]
    for index, view in enumerate(("stand", "walk")):
        left, right = pieces[index * 2:index * 2 + 2]
        for name, part in (("left", left), ("right", right)):
            yield f"{view}_trouser_{name}", fit(part, 64 if index else 58, 249), (0, 0)
        seat = Image.new("RGBA", (86, 42))
        seat.alpha_composite(fit(left.crop((0, 0, left.width, 180)), 46, 42))
        seat.alpha_composite(fit(right.crop((0, 0, right.width, 180)), 46, 42), (40, 0))
        yield f"{view}_trouser_seat", seat, (240 if index == 0 else 244, 290)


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


def profile_parts():
    art = source("walk-parts")
    # Keep the profile face together, then put the hanging hair behind the coat.
    head = crop_shape(art, [(425, 25), (575, 20), (610, 65), (605, 181), (595, 233),
        (562, 279), (532, 302), (492, 297), (468, 257), (445, 240), (431, 206),
        (418, 190), (418, 144), (410, 88)])
    yield "walk_head", fit(head, 105, 150), (257, 9)
    hair = crop_shape(art, [(430, 29), (513, 20), (502, 67), (459, 207), (460, 265),
        (431, 324), (422, 389), (443, 441), (412, 579), (404, 747), (365, 863),
        (307, 908), (224, 858), (194, 782), (230, 679), (257, 579), (282, 484),
        (296, 431), (328, 363), (354, 291), (381, 215), (390, 148), (397, 59)])
    yield "walk_long_hair", fit(hair, 160, 414), (143, 24)
    for side, box in (("left", (756, 849, 936, 1030)), ("right", (992, 849, 1171, 1030))):
        yield f"walk_boot_{side}", fit(island(art, box), 63, 64), (-23, -64)


def appendages():
    art = source("wings-tail")
    left = island(art, (48, 30, 685, 723))
    right = island(art, (848, 30, 1481, 723))
    yield "stand_wing_left", fit(left, 141, 173), (108, 56)
    yield "stand_wing_right", fit(right, 141, 173), (313, 56)
    yield "walk_wing_left", fit(left, 148, 202), (139, 49)

    tail = island(art, (245, 722, 1298, 990))
    alpha = np.asarray(tail.getchannel("A"))
    visible = alpha > 72
    cols = np.flatnonzero(visible.any(axis=0))
    top = visible[:, cols].argmax(axis=0)
    bottom = tail.height - 1 - visible[::-1, cols].argmax(axis=0)
    center = (top + bottom) * .5
    yy, xx = np.indices((312, 52), dtype=float)
    x = np.interp(yy, [0, 311], [cols[-1], cols[0]])
    strip = samples(tail, x, np.interp(x, cols, center) + (xx - 25.5) * 2.4)
    yield "dragon_tail", strip, (0, 0)


def painted_parts():
    yield from coat_parts()
    yield from trouser_parts()
    yield from sleeve_parts()
    yield from profile_parts()
    yield from appendages()
    yield from rear_parts()
