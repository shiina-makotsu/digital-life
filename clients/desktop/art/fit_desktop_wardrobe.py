"""Pack the approved design views into garment regions registered to the existing rig."""

import argparse
import json
from pathlib import Path

from PIL import Image

ROOM = Path(__file__).resolve().parents[1] / "room"

# Each row gives the front, right-facing profile and back crop. The fit is
# measured from the rig pelvis in standing bind coordinates.
# fmt: off
GARMENTS = {
    "underwear-bow": {
        "top": ((158, 128, 407, 354), (129, 48, 310, 286), (92, 579, 315, 790), (-46, -115, 92, 74)),
        "bottom": ((135, 356, 437, 582), (115, 290, 293, 509), (77, 824, 327, 1003), (-54, -24, 108, 86)),
    },
    "underwear-cross": {
        "top": ((621, 54, 912, 368), (491, 15, 694, 275), (455, 526, 699, 748), (-46, -172, 92, 113)),
        "bottom": ((622, 387, 918, 563), (477, 315, 664, 487), (450, 826, 703, 981), (-53, -22, 106, 67)),
    },
    "underwear-bone": {
        "top": ((144, 691, 389, 953), (870, 28, 1044, 272), (846, 546, 1055, 780), (-47, -151, 94, 104)),
        "bottom": ((130, 999, 404, 1190), (864, 328, 1029, 499), (833, 833, 1071, 976), (-54, -23, 108, 74)),
    },
    "underwear-veil": {
        "dress": ((739, 739, 1060, 1164), (1189, 23, 1462, 497), (1152, 526, 1497, 1005), (-86, -175, 172, 258)),
    },
    "pajamas-robe": {
        "dress": ((33, 96, 330, 692), (179, 38, 361, 471), (144, 526, 361, 972), (-63, -164, 126, 255)),
    },
    "pajamas-shorts": {
        "top": ((634, 108, 883, 481), (527, 45, 690, 310), (504, 553, 666, 807), (-46, -151, 92, 130)),
        "bottom": ((592, 496, 927, 695), (513, 313, 682, 455), (480, 816, 690, 960), (-55, -26, 110, 65)),
    },
    "pajamas-slip": {
        "dress": ((32, 748, 339, 1506), (859, 18, 1033, 489), (826, 526, 1037, 1009), (-66, -181, 132, 347)),
    },
    "pajamas-shirt": {
        "dress": ((529, 779, 834, 1364), (1211, 41, 1381, 461), (1180, 541, 1395, 971), (-64, -166, 128, 262)),
    },
    "coat-elegant": {
        "dress": ((164, 116, 415, 789), (246, 10, 415, 455), (244, 464, 419, 884), (-65, -150, 130, 316)),
    },
    "coat-punk": {
        "top": ((598, 44, 798, 303), (639, 69, 786, 351), (627, 563, 795, 766), (-47, -118, 94, 128)),
        "bottom": ((575, 307, 832, 606), None, None, (-55, -18, 110, 92)),
    },
    "coat-knit": {
        "dress": ((161, 871, 446, 1505), (1001, 13, 1159, 444), (990, 463, 1155, 871), (-66, -178, 132, 270)),
    },
    "coat-mesh": {
        "top": ((581, 889, 850, 1146), (1378, 30, 1521, 208), (1381, 484, 1512, 641), (-52, -178, 104, 111)),
        "bottom": ((559, 1207, 870, 1390), (1361, 264, 1523, 384), (1347, 690, 1537, 804), (-58, -33, 116, 62)),
    },
}

# Limb pieces use coordinates along the joint axis, so each piece follows its
# own arm or leg instead of moving with the torso artwork.
ACCESSORIES = {
    "underwear-cross": {
        "cuff": ((959, 165, 1059, 306), (-15, -34, 30, 44)),
        "garter": ((1003, 371, 1145, 555), (-25, 48, 50, 59)),
    },
    "underwear-veil": {
        "hat": ((476, 680, 800, 857), (201, -30, 170, 90)),
        "veil": ((470, 847, 741, 1173), (216, 36, 140, 176)),
    },
    "pajamas-robe": {"sleeve": ((331, 136, 532, 657), (-31, -12, 62, 178))},
    "pajamas-slip": {"sleeve": ((312, 818, 450, 1109), (-25, 63, 50, 64))},
    "pajamas-shirt": {"sleeve": ((842, 823, 990, 1316), (-22, -12, 44, 178))},
    "coat-elegant": {
        "scarf": ((206, 26, 404, 133), (-33, -177, 66, 36)),
        "sleeve": ((47, 201, 163, 494), (-24, 59, 48, 74)),
    },
    "coat-punk": {
        "sleeve": ((852, 88, 975, 491), (-18, 32, 36, 133)),
        "trouser": ((576, 424, 679, 842), (-27, 70, 54, 206)),
    },
    "coat-knit": {"sleeve": ((40, 950, 155, 1408), (-20, -12, 40, 177))},
    "coat-mesh": {
        "sleeve": ((884, 950, 991, 1403), (-18, -12, 36, 176)),
        "garter": ((567, 1406, 695, 1519), (-25, 37, 50, 50)),
    },
}
# fmt: on


class WardrobeAtlas:
    def __init__(self):
        self.image = Image.new("RGBA", (1024, 3072))
        self.x = self.y = self.row = 0

    def add(self, sprite, plane):
        x, y, width, height = plane
        if self.x + width + 3 > self.image.width:
            self.x, self.y, self.row = 0, self.y + self.row + 3, 0
        region = [self.x, self.y, x, y, width, height]
        self.image.paste(sprite.resize((width, height), Image.Resampling.LANCZOS), region[:2])
        self.x += width + 3
        self.row = max(self.row, height)
        return region

    def save(self):
        self.image.crop((0, 0, self.image.width, self.y + self.row)).save(
            ROOM / "assets/objects/rig-desktop-wardrobe.webp", lossless=True
        )


def garment_crop(source, box, style, piece, view):
    sprite = source.crop(box)
    alpha = sprite.getchannel("A").point(lambda value: min(255, max(0, (value - 22) * 255 // 210)))
    # Select the fabric when separate pieces share part of the same crop box.
    if (style, piece, view) == ("pajamas-slip", "dress", "front"):
        alpha.paste(0, (312 - box[0], 0, sprite.width, 1111 - box[1]))
    if (style, piece, view) == ("coat-elegant", "dress", "front"):
        alpha.paste(0, (378 - box[0], 0, sprite.width, 352 - box[1]))
        alpha.paste(0, (0, 0, 62, 15))
    if (style, piece, view) == ("coat-punk", "bottom", "front"):
        for left, right in ((0, 98), (150, sprite.width)):
            alpha.paste(0, (left, 194, right, sprite.height))
    if (style, piece, view) in {
        ("coat-elegant", "dress", "side"),
        ("pajamas-slip", "dress", "front"),
    }:
        bounds = (302, 263, 352, 423) if view == "side" else (57, 1187, 91, 1437)
        for y in range(bounds[1], bounds[3]):
            for x in range(bounds[0], bounds[2]):
                point = x - box[0], y - box[1]
                red, green, blue, _ = sprite.getpixel(point)
                if red > 105 and red > blue + 18 and red > green + 6:
                    alpha.putpixel(point, 0)
    sprite.putalpha(alpha)
    if not alpha.getbbox():
        raise ValueError(f"Empty crop: {style} {view} {piece}")
    return sprite


def fit_plane(style, view, piece, plane):
    x, y, width, height = plane
    if style == "coat-punk" and view != "front" and piece == "top":
        y, height = -118, 192  # The visible belt and hip panels are one piece in these views.
    if style == "coat-elegant" and view != "front" and piece == "dress":
        y, height = -177, 343  # The scarf is already folded into the other views.
    if view == "side":
        width = round(width * (0.68 if width > 140 else 0.73))
        x = 2 - width // 2
    return x, y, width, height


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "boards",
        nargs=6,
        type=Path,
        metavar="BOARD",
        help="Front and side/back for underwear, pajamas and daywear, in that order",
    )
    args = parser.parse_args()
    boards = [Image.open(path).convert("RGBA") for path in args.boards]
    atlas = WardrobeAtlas()
    regions = {}
    for style, pieces in GARMENTS.items():
        family = ("underwear", "pajamas", "coat").index(style.split("-")[0])
        front, other = boards[2 * family : 2 * family + 2]
        regions[style] = {}
        for column, view in enumerate(("front", "side", "back")):
            drawing = front if view == "front" else other
            view_regions = regions[style][view] = {}
            for name, boxes in pieces.items():
                box = boxes[column]
                if box:
                    sprite = garment_crop(drawing, box, style, name, view)
                    view_regions[name] = atlas.add(sprite, fit_plane(style, view, name, boxes[-1]))
        for name, (box, fit) in ACCESSORIES.get(style, {}).items():
            regions[style][name] = atlas.add(garment_crop(front, box, style, name, "front"), fit)

    regions["underwear-veil"]["lace"] = atlas.add(
        garment_crop(boards[0], (1038, 750, 1127, 817), "underwear-veil", "lace", "front"),
        (-26, 0, 52, 18),
    )
    atlas.save()
    lines = [f"  {json.dumps(style)}: {json.dumps(parts)}," for style, parts in regions.items()]
    (ROOM / "room-wardrobe-art.js").write_text(
        "// Generated by art/fit_desktop_wardrobe.py.\nconst roomDesktopWardrobeRegions = {\n"
        + "\n".join(lines)
        + "\n}\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
