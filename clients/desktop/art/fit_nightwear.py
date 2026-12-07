"""Register the painted Makotsu outfit and skin to the bedroom rig's bind pose."""

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

ART = Path(__file__).resolve().parent
SOURCES = ART / "sources"
ATLAS = ART.parent / "room" / "assets" / "objects" / "rig-nightwear-body.webp"

# These contours separate the limbs from the painted, fitted torso. Vertical
# registration keeps the collar, pelvic joint and hem on their own rig knots.
FRONT_NECK = [
    (398, 309),
    (420, 313),
    (438, 309),
    (459, 299),
    (463, 319),
    (472, 329),
    (494, 332),
    (515, 338),
    (524, 353),
    (514, 372),
    (512, 402),
    (512, 436),
    (497, 469),
    (488, 514),
]
FRONT_RETURN = [
    (351, 509),
    (350, 477),
    (342, 440),
    (346, 398),
    (347, 371),
    (346, 351),
    (357, 336),
    (372, 332),
    (390, 328),
    (396, 319),
]
FRONT_BRIEFS = [
    (501, 553),
    (516, 587),
    (521, 614),
    (516, 648),
    (498, 672),
    (455, 685),
    (421, 690),
    (383, 679),
    (344, 656),
    (326, 634),
    (329, 600),
    (336, 561),
]
FRONT_SKIRT = [
    (498, 543),
    (517, 563),
    (529, 600),
    (541, 665),
    (549, 727),
    (558, 795),
    (567, 870),
    (577, 947),
    (583, 1017),
    (605, 1094),
    (606, 1120),
    (597, 1142),
    (590, 1165),
    (570, 1178),
    (546, 1190),
    (522, 1196),
    (482, 1194),
    (446, 1207),
    (422, 1209),
    (395, 1194),
    (363, 1196),
    (338, 1185),
    (306, 1176),
    (279, 1161),
    (262, 1145),
    (263, 1115),
    (270, 1080),
    (288, 1017),
    (302, 947),
    (311, 864),
    (319, 793),
    (321, 724),
    (326, 660),
    (333, 600),
    (344, 555),
]
PROFILE_TOP = [
    (419, 198),
    (462, 201),
    (455, 219),
    (460, 236),
    (474, 260),
    (495, 274),
    (510, 290),
    (519, 308),
    (517, 328),
    (506, 346),
    (500, 367),
    (492, 386),
]
PROFILE_RETURN = [
    (421, 385),
    (418, 360),
    (417, 341),
    (414, 327),
    (412, 315),
    (411, 294),
    (409, 271),
    (407, 253),
    (417, 239),
    (423, 223),
    (425, 208),
]
PROFILE_BRIEFS = [
    (488, 401),
    (492, 431),
    (501, 461),
    (507, 481),
    (500, 515),
    (497, 533),
    (474, 541),
    (430, 546),
    (410, 546),
    (398, 524),
    (390, 500),
    (390, 476),
    (399, 449),
    (413, 424),
]
PROFILE_SKIRT = [
    (525, 414),
    (531, 441),
    (538, 489),
    (546, 552),
    (549, 607),
    (553, 671),
    (557, 743),
    (563, 817),
    (569, 875),
    (574, 912),
    (575, 947),
    (564, 963),
    (502, 972),
    (449, 967),
    (404, 962),
    (377, 947),
    (375, 927),
    (382, 875),
    (388, 802),
    (393, 747),
    (399, 671),
    (404, 614),
    (409, 560),
    (410, 505),
    (419, 458),
    (434, 426),
]


def cut(image, contour, skirt_start=None, *, preserve_highlights=False):
    result = image.copy()
    alpha = Image.new("L", image.size)
    ImageDraw.Draw(alpha).polygon(contour, fill=255)
    # Use white only as background in the opaque source portraits. Skin, cloth
    # and bright trim remain unchanged throughout the interior of the outline.
    if image.getchannel("A").getextrema() == (255, 255) and not preserve_highlights:
        white = Image.new("RGB", image.size, "white")
        red, green, blue = image.convert("RGB").split()
        chroma = ImageChops.subtract(
            ImageChops.lighter(red, ImageChops.lighter(green, blue)),
            ImageChops.darker(red, ImageChops.darker(green, blue)),
        )
        dark = ImageChops.difference(image.convert("RGB"), white).convert("L")
        ink = ImageChops.lighter(
            dark.point(lambda value: max(0, min(255, (value - 4) * 50))),
            chroma.point(lambda value: max(0, min(255, (value - 8) * 32))),
        )
        alpha = ImageChops.multiply(alpha, ink)
    else:
        alpha = ImageChops.multiply(
            alpha, image.getchannel("A").point(lambda value: 0 if value < 120 else value)
        )
    if skirt_start is not None:
        left, _, right, bottom = alpha.getbbox()
        draw = ImageDraw.Draw(alpha)
        for y in range(skirt_start, bottom):
            edge = [
                x
                for x in range(left, right)
                if alpha.getpixel((x, y)) > 150 and max(image.getpixel((x, y))[:3]) < 125
            ]
            cloth = [x for a, x, b in zip(edge, edge[1:], edge[2:], strict=False) if b - a == 2]
            if len(cloth) < 6:
                draw.line((left, y, right, y), fill=0)
            else:
                draw.line((left, y, cloth[0] - 2, y), fill=0)
                draw.line((cloth[-1] + 2, y, right, y), fill=0)
    result.putalpha(alpha)
    return result


def fit(image, contour, x_range, y_knots, width, *, skirt_start=None, preserve_highlights=False):
    masked = cut(image, contour, skirt_start, preserve_highlights=preserve_highlights)
    result = Image.new("RGBA", (width, y_knots[-1][1]))
    for (top, y), (bottom, end) in zip(y_knots, y_knots[1:], strict=False):
        section = masked.crop((x_range[0], top, x_range[1], bottom))
        result.paste(section.resize((width, end - y), Image.Resampling.LANCZOS), (0, y))
    return result


def limb(image, points, width, height):
    """Sample the original painted skin along a limb's silhouette and straighten it."""
    result = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(result)
    for (row, start, end), (next_row, next_start, next_end) in zip(
        points, points[1:], strict=False
    ):
        for y in range(row, next_row):
            t = (y - row) / (next_row - row)
            left = tuple(a + t * (b - a) for a, b in zip(start, next_start, strict=True))
            right = tuple(a + t * (b - a) for a, b in zip(end, next_end, strict=True))
            for x in range(width):
                u = x / (width - 1)
                cx, cy = (round(a + u * (b - a)) for a, b in zip(left, right, strict=True))
                red, green, blue, _ = image.getpixel((cx, cy))
                if red < 207 or red - blue < 15 or red - green > 60:
                    red, green, blue = image.getpixel(
                        (round((left[0] + right[0]) / 2), round((left[1] + right[1]) / 2))
                    )[:3]
                if red < 207 or red - blue < 15 or red - green > 60:
                    red, green, blue = (248, 225, 211)
                shade = 1 - 0.15 * (abs(2 * u - 1) ** 2)
                draw.point(
                    (x, y),
                    fill=(round(red * shade), round(green * shade), round(blue * shade), 255),
                )
    return result.filter(ImageFilter.GaussianBlur(0.95))


def main():
    front = Image.open(SOURCES / "makotsu-fitted-underwear.webp").convert("RGBA")
    dress = Image.open(SOURCES / "makotsu-fitted-sleepdress.webp").convert("RGBA")
    side = Image.open(SOURCES / "makotsu-fitted-profile.webp").convert("RGBA")
    atlas = Image.new("RGBA", (924, 514))
    atlas.paste(
        fit(
            dress,
            FRONT_NECK + FRONT_SKIRT + FRONT_RETURN,
            (250, 620),
            [(296, 0), (607, 178), (1213, 447)],
            194,
            skirt_start=605,
        ),
        (0, 0),
    )
    atlas.paste(
        fit(
            front,
            FRONT_NECK + FRONT_BRIEFS + FRONT_RETURN,
            (315, 531),
            [(296, 0), (607, 178), (693, 222)],
            113,
        ),
        (200, 0),
    )
    atlas.paste(
        fit(
            side,
            PROFILE_TOP + PROFILE_BRIEFS + PROFILE_RETURN,
            (387, 529),
            [(194, 0), (480, 178), (550, 220)],
            91,
        ),
        (319, 0),
    )
    offset = 640
    side_dress = [
        (x + offset, y)
        for x, y in PROFILE_TOP + [(x - 14, y) for x, y in PROFILE_SKIRT] + PROFILE_RETURN
    ]
    profile_gown = fit(
        side,
        side_dress,
        (359 + offset, 565 + offset),
        [(194, 0), (480, 178), (973, 446)],
        132,
        skirt_start=590,
    )
    atlas.paste(profile_gown, (416, 0))
    # The left seam opens above the knee, as seen in the supplied front view.
    left_gown = profile_gown.copy()
    slit = Image.new("L", left_gown.size, 255)
    ImageDraw.Draw(slit).polygon([(90, 269), (92, 301), (102, 446), (72, 446), (83, 330)], fill=0)
    left_gown.putalpha(ImageChops.multiply(left_gown.getchannel("A"), slit))
    atlas.paste(left_gown, (685, 0))

    dress_neckline = [
        (372, 327),
        (388, 329),
        (379, 389),
        (399, 402),
        (419, 420),
        (446, 398),
        (471, 381),
        (476, 329),
        (497, 324),
        (492, 368),
        (487, 383),
        (501, 408),
        (506, 438),
        (501, 459),
        (488, 514),
    ]
    gown = cut(
        dress,
        dress_neckline + FRONT_SKIRT + [(355, 504), (351, 463), (345, 437), (351, 407), (364, 380)],
        605,
    )
    garment_alpha = gown.getchannel("A")
    ImageDraw.Draw(garment_alpha).polygon(
        [
            (468, 728),
            (470, 792),
            (474, 876),
            (475, 1022),
            (463, 1188),
            (440, 1210),
            (449, 1131),
            (446, 952),
            (455, 807),
        ],
        fill=0,
    )
    gown.putalpha(garment_alpha)
    atlas.paste(
        gown.crop((250, 320, 620, 1213)).resize((102, 256), Image.Resampling.LANCZOS), (821, 0)
    )

    face = [
        (422, 104),
        (447, 106),
        (472, 114),
        (493, 127),
        (513, 149),
        (526, 177),
        (533, 206),
        (538, 239),
        (541, 275),
        (541, 306),
        (536, 332),
        (514, 337),
        (489, 333),
        (472, 315),
        (459, 303),
        (433, 311),
        (405, 306),
        (383, 293),
        (367, 282),
        (360, 302),
        (353, 313),
        (341, 280),
        (334, 253),
        (328, 223),
        (327, 192),
        (336, 163),
        (350, 139),
        (372, 121),
        (398, 110),
    ]
    atlas.paste(
        fit(front, face, (323, 550), [(102, 0), (340, 135)], 124, preserve_highlights=True),
        (554, 0),
    )
    profile_face = [
        (346, 82),
        (354, 61),
        (377, 44),
        (399, 37),
        (425, 36),
        (450, 41),
        (473, 50),
        (490, 65),
        (502, 85),
        (510, 113),
        (509, 139),
        (503, 158),
        (508, 167),
        (501, 182),
        (491, 205),
        (465, 209),
        (449, 228),
        (431, 231),
        (414, 226),
        (401, 223),
        (393, 205),
        (385, 190),
        (364, 173),
        (352, 155),
        (343, 130),
        (341, 104),
    ]
    atlas.paste(fit(side, profile_face, (333, 511), [(34, 0), (239, 124)], 106), (554, 140))

    arm = limb(
        front,
        [
            (0, (522, 341), (528, 345)),
            (28, (520, 365), (544, 369)),
            (90, (538, 454), (568, 450)),
            (108, (552, 504), (582, 498)),
            (155, (583, 571), (609, 563)),
            (199, (607, 616), (625, 606)),
        ],
        42,
        199,
    )
    atlas.paste(arm, (200, 229))
    leg = limb(
        side,
        [
            (0, (403, 510), (481, 510)),
            (53, (409, 615), (475, 615)),
            (114, (417, 706), (456, 703)),
            (154, (396, 786), (442, 783)),
            (210, (401, 877), (430, 873)),
            (257, (405, 950), (431, 947)),
        ],
        64,
        257,
    )
    atlas.paste(leg, (248, 229))
    toned_leg = ImageEnhance.Color(leg.convert("RGB")).enhance(0.32)
    toned_leg = ImageEnhance.Brightness(toned_leg).enhance(0.24)
    toned_leg.putalpha(leg.getchannel("A"))
    atlas.paste(toned_leg, (319, 229))

    foot = [
        (399, 943),
        (436, 942),
        (447, 958),
        (465, 975),
        (501, 985),
        (511, 991),
        (510, 999),
        (450, 1000),
        (405, 1000),
        (393, 991),
        (394, 974),
    ]
    atlas.paste(fit(side, foot, (390, 514), [(943, 0), (1002, 31)], 62), (554, 272))
    foot_front = [
        (410, 1142),
        (452, 1142),
        (458, 1185),
        (453, 1200),
        (443, 1208),
        (407, 1210),
        (397, 1201),
        (394, 1188),
        (401, 1175),
    ]
    atlas.paste(fit(front, foot_front, (392, 461), [(1142, 0), (1210, 34)], 35), (622, 272))
    atlas.save(ATLAS, quality=94, alpha_quality=100, method=6)


if __name__ == "__main__":
    main()
