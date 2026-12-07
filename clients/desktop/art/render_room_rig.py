"""Build registered Makotsu attachments from both original body poses."""

import argparse
import io
import json
from pathlib import Path

import numpy as np
from makotsu_parts import (
    PROFILE_COAT_OPENING,
    PROFILE_COAT_OVERLAP,
    PROFILE_COAT_SEAM,
    painted_parts,
)
from PIL import Image, ImageDraw

ROOM = Path(__file__).resolve().parents[1] / "room"
OUT = ROOM / "assets" / "objects" / "rig-actor-parts.webp"
MANIFEST = ROOM / "room-rig-parts.js"
TILE = 627

# Claim each visible pixel once in the setup pose. The silhouettes for the
# animated limbs are separate, with the material continued under their seams.
UPRIGHT = {
    "hand_left": [(208, 321), (229, 326), (218, 370), (206, 369), (200, 350)],
    "hand_right": [(335, 329), (372, 318), (377, 355), (363, 375), (348, 379), (337, 363)],
    "boot_left": [(224, 521), (291, 519), (291, 604), (218, 604)],
    "boot_right": [(306, 520), (348, 518), (356, 604), (296, 604)],
    "head": [(205, 8), (345, 8), (343, 128), (313, 150), (251, 159), (227, 156), (210, 104)],
    "hair_left": [
        (233, 135),
        (253, 140),
        (241, 194),
        (226, 228),
        (214, 259),
        (208, 293),
        (192, 290),
        (187, 255),
        (205, 221),
        (221, 183),
    ],
    "hair_right": [
        (322, 121),
        (344, 118),
        (363, 159),
        (372, 193),
        (405, 233),
        (418, 274),
        (407, 321),
        (391, 335),
        (368, 336),
        (375, 313),
        (363, 282),
        (349, 254),
        (338, 218),
        (327, 172),
    ],
    "sleeve_left": [
        (225, 164),
        (246, 175),
        (245, 214),
        (224, 328),
        (204, 318),
        (210, 266),
        (216, 210),
    ],
    "sleeve_right": [
        (310, 161),
        (339, 149),
        (358, 222),
        (375, 323),
        (330, 337),
        (318, 294),
        (315, 254),
        (310, 209),
    ],
    "tail": [
        (366, 329),
        (435, 338),
        (467, 376),
        (470, 461),
        (393, 466),
        (381, 448),
        (419, 417),
        (418, 381),
        (372, 367),
    ],
    "wing_left": [
        (114, 42),
        (232, 31),
        (235, 78),
        (218, 109),
        (220, 157),
        (211, 193),
        (205, 235),
        (186, 299),
        (110, 300),
    ],
    "wing_right": [
        (336, 22),
        (505, 21),
        (509, 305),
        (423, 304),
        (397, 238),
        (368, 225),
        (359, 173),
        (347, 145),
    ],
    "leg_left": [
        (252, 322),
        (284, 320),
        (289, 364),
        (288, 418),
        (287, 478),
        (285, 522),
        (255, 523),
        (249, 477),
        (247, 417),
        (245, 361),
    ],
    "leg_right": [
        (283, 322),
        (302, 322),
        (315, 367),
        (325, 414),
        (334, 466),
        (343, 519),
        (312, 523),
        (301, 477),
        (291, 423),
        (284, 367),
    ],
}


def polygon(points):
    result = Image.new("L", (TILE, TILE))
    ImageDraw.Draw(result).polygon(points, fill=255)
    return np.asarray(result) != 0


def setup_parts(original, shapes, waist):
    rgba = np.asarray(original)
    labels = np.full(rgba.shape[:2], "", dtype="U14")
    for name, outline in shapes.items():
        labels[polygon(outline) & (labels == "")] = name
    # The coat includes the hem, lining and original piping between the legs.
    # Torso and coat share a registered edge at the waist.
    labels[(labels == "") & (np.arange(TILE)[:, None] >= waist)] = "coat"
    labels[labels == ""] = "torso"
    parts = {}
    for name in (*shapes, "coat", "torso"):
        pixels = np.where((labels == name)[:, :, None], rgba, 0)
        parts[name] = Image.fromarray(pixels)
    reconstructed = np.sum([np.asarray(part, dtype=np.uint16) for part in parts.values()], axis=0)
    if not np.array_equal(reconstructed, rgba):
        raise ValueError("The registered attachments must recover the complete original cel")
    return parts


def wipe_head_parts(pieces):
    joined = Image.new("RGBA", (TILE, TILE))
    for name in ("head", "hair_left", "hair_right"):
        joined.alpha_composite(pieces[name])
    moving = polygon(
        [
            (233, 17),
            (337, 17),
            (341, 35),
            (341, 79),
            (351, 122),
            (362, 153),
            (372, 194),
            (421, 263),
            (419, 309),
            (401, 341),
            (359, 341),
            (368, 308),
            (360, 271),
            (351, 234),
            (348, 193),
            (345, 162),
            (342, 150),
            (336, 141),
            (329, 137),
            (321, 135),
            (316, 136),
            (312, 144),
            (307, 153),
            (300, 157),
            (300, 143),
            (302, 122),
            (293, 129),
            (285, 133),
            (277, 137),
            (267, 134),
            (257, 129),
            (253, 126),
            (255, 140),
            (250, 151),
            (247, 159),
            (245, 179),
            (238, 202),
            (229, 225),
            (212, 271),
            (212, 297),
            (186, 301),
            (185, 250),
            (216, 221),
            (227, 197),
            (233, 181),
            (238, 165),
            (239, 153),
            (239, 141),
            (238, 129),
            (235, 117),
            (231, 108),
            (229, 99),
            (225, 89),
            (225, 80),
            (227, 72),
            (230, 64),
            (234, 56),
            (238, 48),
            (241, 43),
            (245, 36),
        ]
    )
    rgba = np.asarray(joined)
    return {
        "stand_wipe_face": (Image.fromarray(np.where(moving[:, :, None], rgba, 0)), (0, 0)),
        "stand_wipe_underlay": (Image.fromarray(np.where(moving[:, :, None], 0, rgba)), (0, 0)),
    }


def build():
    source = Image.open(ROOM / "assets" / "makotsu" / "bed-rise.webp").convert("RGBA")
    upright = source.crop((TILE, TILE, TILE * 2, TILE * 2))
    pieces = setup_parts(upright, UPRIGHT, 316)
    originals = ("head", "hair_left", "hair_right", "boot_left", "boot_right")
    images = {"stand_" + name: (pieces[name], (0, 0)) for name in originals}
    images.update({name: (part, offset) for name, part, offset in painted_parts()})
    images.update(wipe_head_parts(pieces))

    width = 1320
    x = y = 3
    row_height = 0
    entries = []
    manifest = {}
    for name, (part, (ox, oy)) in images.items():
        bounds = (
            (0, 0, *part.size)
            if "_coat_" in name
            or "_trouser_" in name
            or name.startswith("sleeve_")
            or name == "dragon_tail"
            else part.getbbox()
        )
        cropped = part.crop(bounds)
        if x + cropped.width + 3 > width:
            x, y, row_height = 3, y + row_height + 4, 0
        entries.append((cropped, (x, y)))
        manifest[name] = [x, y, bounds[0] + ox, bounds[1] + oy, cropped.width, cropped.height]
        x += cropped.width + 4
        row_height = max(row_height, cropped.height)
    atlas = Image.new("RGBA", (width, y + row_height + 3))
    for part, offset in entries:
        atlas.paste(part, offset)
    stream = io.BytesIO()
    atlas.save(stream, "WEBP", lossless=True, method=6)
    manifest_js = "// Generated by art/render_room_rig.py.\nconst roomRigParts = " + json.dumps(
        manifest, indent=2
    )
    rows, columns = zip(*PROFILE_COAT_SEAM)
    seam = json.dumps(
        {
            "rows": rows,
            "columns": columns,
            "opening": PROFILE_COAT_OPENING,
            "overlapEnd": PROFILE_COAT_OPENING + PROFILE_COAT_OVERLAP,
        }
    )
    return stream.getvalue(), manifest_js + "\nconst roomProfileCoatSeam = " + seam + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    atlas, manifest = build()
    if args.check:
        if OUT.read_bytes() != atlas or MANIFEST.read_text(encoding="utf-8") != manifest:
            raise SystemExit("Room parts differ from the original art. Rebuild the rig atlas.")
    else:
        OUT.write_bytes(atlas)
        MANIFEST.write_text(manifest, encoding="utf-8")


if __name__ == "__main__":
    main()
