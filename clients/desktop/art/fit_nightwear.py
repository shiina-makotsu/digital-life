"""Register independent skin, limbs, and matching nightwear from Makotsu's artwork."""

import json
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

ART = Path(__file__).resolve().parent
SOURCES = ART / "sources"
ROOM = ART.parent / "room"

# The coordinates follow the original painted outer contours. Every piece
# within an orthographic view shares this source scale and hip registration.
# fmt: off
FRONT_BODY = [
    (397,280),(416,277),(440,278),(459,282),(464,323),(480,330),(503,334),
    (515,342),(520,352),(511,379),(509,403),(513,431),(505,459),(490,477),
    (476,524),(483,544),(501,574),(515,606),(515,633),(497,657),(463,674),
    (423,688),(385,675),(352,656),(331,632),(328,605),(341,573),(356,545),
    (365,524),(353,483),(344,460),(341,430),(347,401),(349,377),(341,353),
    (350,340),(371,334),(389,330),(396,320),
]
FRONT_BRA = [
    (364,333),(379,330),(383,345),(376,365),(373,383),(391,385),(404,399),
    (421,419),(435,404),(451,392),(478,384),(472,359),(467,337),(482,332),
    (488,352),(493,379),(508,405),(518,419),(514,438),(507,463),(492,463),
    (480,502),(480,527),(491,549),(500,567),(507,588),(493,581),(475,568),
    (458,552),(448,535),(438,503),(425,468),(411,488),(399,521),(383,548),
    (365,567),(344,583),(332,591),(338,570),(352,549),(356,523),(356,500),
    (350,467),(337,456),(332,424),(337,413),(349,397),(355,377),(360,348),
]
FRONT_BRIEFS = [
    (333,572),(358,581),(399,587),(419,585),(450,588),(488,580),(506,575),
    (522,588),(523,612),(512,622),(502,637),(482,647),(460,658),(441,674),
    (425,689),(413,685),(399,670),(379,654),(354,641),(335,625),(320,614),
    (321,591),
]
FRONT_DRESS = [
    (363,335),(376,328),(388,330),(380,356),(377,380),(384,389),(408,407),
    (420,422),(439,401),(461,385),(470,374),(475,334),(493,325),(500,328),
    (492,357),(487,380),(501,396),(512,428),(505,456),(489,472),(483,502),
    (487,521),(507,544),(522,572),(537,614),(546,664),(552,702),(316,702),
    (322,660),(328,611),(338,565),(349,541),(357,522),(358,492),(351,468),
    (337,453),(331,425),(337,400),(349,383),(356,354),
]
FRONT_SKIRT = [
    (334,569),(513,569),(536,624),(551,709),(560,780),(567,858),(578,947),
    (593,1038),(605,1117),(599,1145),(591,1167),(571,1187),(548,1199),
    (516,1200),(477,1196),(449,1210),(418,1212),(390,1201),(354,1203),
    (328,1186),(304,1182),(281,1167),(260,1154),(262,1110),(278,1037),
    (292,964),(307,876),(316,792),(319,719),(325,636),
]
FRONT_FRINGE = [
    [(370,297),(386,294),(396,318),(405,349),(411,377),(409,398),(403,416),
     (394,428),(391,424),(397,406),(400,383),(397,361),(388,334),(379,316)],
    [(453,298),(472,296),(470,318),(461,347),(453,380),(450,407),(452,423),
     (449,437),(444,429),(441,412),(441,394),(446,361),(452,335)],
]
FRONT_HAIR = [
    [(340,239),(374,260),(379,301),(368,348),(358,390),(352,436),(345,507),
     (353,564),(343,614),(321,619),(297,613),(281,591),(264,548),(261,512),
     (264,470),(277,421),(300,378),(319,328),(332,285)],
    [(515,235),(543,257),(547,298),(566,346),(596,382),(624,425),(634,464),
     (639,505),(621,548),(604,588),(573,615),(544,628),(517,622),(516,588),
     (524,550),(521,506),(514,467),(519,435),(518,383),(508,347),(498,309)],
]
SIDE_BODY = [
    (419,197),(453,196),(458,221),(473,253),(495,271),(512,293),(519,309),
    (516,329),(505,347),(501,375),(493,411),(498,449),(506,477),(502,516),
    (486,539),(449,549),(412,547),(397,527),(389,505),(391,474),(403,447),
    (416,421),(425,392),(418,365),(411,342),(403,326),(398,299),(402,269),
    (409,244),(419,223),
]
SIDE_BRA = [
    (414,236),(431,229),(447,231),(458,243),(469,261),(478,277),(504,280),
    (522,299),(523,322),(508,344),(502,365),(494,394),(492,417),(499,440),
    (493,450),(485,433),(476,443),(469,462),(460,442),(456,424),(443,414),
    (431,405),(419,414),(422,392),(420,367),(411,340),(402,327),(404,312),
    (418,331),(431,330),(444,317),(455,296),(454,278),(445,255),(434,241),
    (421,243),(409,258),
]
SIDE_BRIEFS = [
    (395,451),(413,451),(441,449),(470,450),(496,454),(508,462),(512,481),
    (507,515),(496,521),(485,510),(470,496),(446,484),(428,485),(416,493),
    (404,516),(396,532),(387,512),(385,489),(390,465),
]
SIDE_DRESS = [
    (408,239),(421,229),(438,231),(454,242),(469,263),(484,277),(503,280),
    (520,294),(523,318),(513,340),(504,356),(500,387),(498,426),(504,448),
    (515,470),(524,505),(528,549),(385,549),(386,513),(394,464),(408,431),
    (423,414),(425,388),(415,361),(408,338),(404,319),(416,331),(433,326),
    (448,310),(456,283),(451,260),(441,246),(430,242),(418,247),(409,258),
]
SIDE_SKIRT = [
    (401,448),(507,448),(522,486),(534,548),(541,630),(548,711),(554,804),
    (563,880),(571,946),(561,961),(531,970),(483,964),(441,971),(398,965),
    (367,952),(349,940),(352,919),(369,844),(375,755),(382,672),(389,582),
    (390,519),
]
FRONT_FACE = [
    (422,104),(447,106),(472,114),(493,127),(513,149),(526,177),(533,206),
    (538,239),(541,275),(541,306),(536,332),(514,337),(489,333),(472,315),
    (459,303),(433,311),(405,306),(383,293),(367,282),(360,302),(353,313),
    (341,280),(334,253),(328,223),(327,192),(336,163),(350,139),(372,121),(398,110),
]
SIDE_FACE = [
    (346,82),(354,61),(377,44),(399,37),(425,36),(450,41),(473,50),(490,65),
    (502,85),(510,113),(509,139),(503,158),(508,167),(501,182),(491,205),
    (465,209),(449,228),(431,231),(414,226),(401,223),(393,205),(385,190),
    (364,173),(352,155),(343,130),(341,104),
]
# fmt: on


class Atlas:
    def __init__(self):
        self.image = Image.new("RGBA", (1024, 1536))
        self.regions = {}
        self.skirt_edges = {}
        self.x = self.y = self.line_height = 0

    def add(self, name, image, x=0, y=0):
        w, h = image.size
        if self.x + w > self.image.width:
            self.y += self.line_height + 4
            self.x = self.line_height = 0
        self.image.paste(image, (self.x, self.y))
        self.regions[name] = [self.x, self.y, x, y, w, h]
        self.x += w + 4
        self.line_height = max(self.line_height, h)

    def record_skirt(self, name, image, top=0):
        w, h = image.size
        alpha = image.getchannel("A").point(lambda value: 255 if value > 100 else 0)
        bounds = []
        for row in range(top, h + 7, 7):
            y = min(row, h - 1)
            box = alpha.crop((0, y, w, y + 1)).getbbox()
            if box:
                bounds.append([y, box[0], box[2]])
        self.skirt_edges[name] = bounds

    def save(self):
        assert self.y + self.line_height <= self.image.height
        self.image.crop((0, 0, 1024, self.y + self.line_height)).save(
            ROOM / "assets/objects/rig-nightwear-body.webp", quality=96, alpha_quality=100, method=6
        )
        rows = [f"  {name}: {json.dumps(values)}," for name, values in self.regions.items()]
        edges = [f"  {name}: {json.dumps(values)}," for name, values in self.skirt_edges.items()]
        (ROOM / "room-nightwear-art.js").write_text(
            "// Generated by art/fit_nightwear.py. Offset pairs are relative to the hip for clothes.\n"
            "const roomFittedNightwear = {\n"
            + "\n".join(rows)
            + "\n}\n"
            + "const roomFittedSkirtEdges = {\n"
            + "\n".join(edges)
            + "\n}\n",
            encoding="utf-8",
        )


def rgba(filename):
    image = Image.open(SOURCES / filename).convert("RGBA")
    if image.getchannel("A").getextrema() == (255, 255):
        paper = Image.new("L", image.size)
        paper.putdata(
            [
                255 if min(r, g, b) >= 233 and max(r, g, b) - min(r, g, b) < 12 else 0
                for r, g, b, _ in image.get_flattened_data()
            ]
        )
        if paper.getpixel((0, 0)):
            ImageDraw.floodfill(paper, (0, 0), 128)
            image.putalpha(paper.point(lambda value: 0 if value == 128 else 255))
    return image


def contour_mask(size, polygons):
    mask = Image.new("L", size)
    draw = ImageDraw.Draw(mask)
    for polygon in polygons:
        draw.polygon(polygon, fill=255)
    return mask


def skin_color(r, g, b):
    return r > 163 and 6 < r - g < 70 and r - b > 13


def body_surface(source, contour, box, *, back=False, neck_fill=0):
    mask = contour_mask(source.size, [contour]).crop(box)
    image = source.crop(box)
    body = Image.new("RGBA", mask.size)
    draw = ImageDraw.Draw(body)
    skin = Image.new("L", image.size)
    if not back:
        skin.putdata(
            [
                255 if a > 165 and skin_color(r, g, b) else 0
                for r, g, b, a in image.get_flattened_data()
            ]
        )
    soften = skin.filter(ImageFilter.GaussianBlur(4.2))
    for y in range(mask.height):
        for x in range(mask.width):
            opacity = mask.getpixel((x, y))
            if not opacity:
                continue
            r, g, b, _ = image.getpixel((x, y))
            mix = soften.getpixel((x, y)) / 255 if skin.getpixel((x, y)) else 0
            if neck_fill:
                mix *= min(1, max(0, (y - neck_fill) / 22))
            shade = (1 - abs(2 * x / mask.width - 1) ** 1.4) * 8
            tone = (241 + shade, 217 + shade, 204 + shade)
            r, g, b = (round(q + (p - q) * mix) for p, q in zip((r, g, b), tone, strict=True))
            draw.point((x, y), (r, g, b, opacity))
    return body


def garment(source, contours, box, retained=()):
    """Keep artwork inside the sewn outline and discard exposed body pixels."""
    size = source.size
    cut = source.crop(box)
    outline = contour_mask(size, contours).crop(box)
    detail = contour_mask(size, retained).crop(box)
    alpha = Image.new("L", cut.size)
    pixels = cut.get_flattened_data()
    limits = outline.get_flattened_data()
    keep = detail.get_flattened_data()
    alpha.putdata(
        [
            min(a, m)
            if m and (d or (not skin_color(r, g, b) and (min(r, g, b) < 153 or b - r > 23)))
            else 0
            for (r, g, b, a), m, d in zip(pixels, limits, keep, strict=True)
        ]
    )
    neighbourhood = alpha.filter(ImageFilter.MaxFilter(7))
    alpha.putdata(
        [
            max(value, min(a, m))
            if adjacent > 220 and min(r, g, b) > 154 and max(r, g, b) - min(r, g, b) < 20
            else value
            for (r, g, b, a), m, value, adjacent in zip(
                pixels,
                limits,
                alpha.get_flattened_data(),
                neighbourhood.get_flattened_data(),
                strict=True,
            )
        ]
    )
    cut.putalpha(alpha)
    return cut


def extract(source, contours, box):
    image = source.crop(box)
    alpha = contour_mask(source.size, contours).crop(box)
    image.putalpha(ImageChops.multiply(alpha, image.getchannel("A")))
    return image


def resize_piece(atlas, name, image, box, plane, *, skirt=False):
    left, top, right, bottom = box
    hip_x, hip_y, sx, sy, skirt_scale = plane
    ox = round((left - hip_x) * sx)
    w = round((right - hip_x) * sx) - ox
    offset = round((top - hip_y) * sy)
    if skirt:
        split = round((hip_y - top) * sy)
        h = round((bottom - hip_y) * skirt_scale) + split
        resized = Image.new("RGBA", (w, h))
        resized.paste(
            image.crop((0, 0, image.width, hip_y - top)).resize(
                (w, split), Image.Resampling.LANCZOS
            )
        )
        resized.paste(
            image.crop((0, hip_y - top, image.width, image.height)).resize(
                (w, h - split), Image.Resampling.LANCZOS
            ),
            (0, split),
        )
    else:
        h = round((bottom - hip_y) * sy) - offset
        resized = image.resize((w, h), Image.Resampling.LANCZOS)
    atlas.add(name, resized, ox, offset)
    if skirt:
        atlas.record_skirt(name.removesuffix("Dress") + "Skirt", resized, top=split)


def join_dress(source, bodice, bodice_box, skirt, skirt_box):
    """Register both garment masks back to the same source pixels before binding."""
    left = min(bodice_box[0], skirt_box[0])
    top = min(bodice_box[1], skirt_box[1])
    box = (left, top, max(bodice_box[2], skirt_box[2]), max(bodice_box[3], skirt_box[3]))
    image = source.crop(box)
    masks = []
    for piece, bounds in ((bodice, bodice_box), (skirt, skirt_box)):
        mask = Image.new("L", image.size)
        mask.paste(piece.getchannel("A"), (bounds[0] - left, bounds[1] - top))
        masks.append(mask)
    image.putalpha(ImageChops.lighter(*masks))
    return image, box


def straighten(source, path, half_width, width):
    """Unbend the painted limb along its shoulder, elbow and wrist landmarks."""
    mesh = []
    for (start, cx, cy), (end, x, y) in zip(path, path[1:], strict=False):
        points = (cx - half_width, cy, x - half_width, y, x + half_width, y, cx + half_width, cy)
        mesh.append(((0, start, width, end), points))
    return source.transform(
        (width, path[-1][0]), Image.Transform.MESH, mesh, Image.Resampling.BICUBIC
    )


def split_body(atlas, prefix, image, box, plane, partitions):
    left, top, right, _ = box
    for name, first, last in partitions:
        part = image.crop((0, first - top, image.width, last - top))
        resize_piece(atlas, prefix + name, part, (left, first, right, last), plane)


def clear_surrounding_alpha(image):
    image.putalpha(image.getchannel("A").point(lambda a: min(255, max(0, round((a - 135) * 2.16)))))
    return image


def joint_fade(image, count, *, beginning=False):
    alpha = Image.new("L", image.size, 255)
    draw = ImageDraw.Draw(alpha)
    for y in range(count):
        row = y if beginning else image.height - 1 - y
        draw.line((0, row, image.width, row), fill=round(255 * (y + 1) / (count + 1)))
    image.putalpha(ImageChops.multiply(alpha, image.getchannel("A")))
    return image


def closed_eyes(head):
    # Coordinates are relative to the registered 124 x 135 front head.
    # Paint only the eye sockets. The brows, bangs, blush and jaw are inherited.
    sockets = [
        (
            [
                (24, 84),
                (27, 81),
                (32, 78),
                (41, 77),
                (47, 78),
                (49, 81),
                (48, 88),
                (45, 92),
                (38, 94),
                (31, 92),
                (28, 89),
                (24, 87),
            ],
            [(27, 85), (30, 87), (34, 88), (39, 88), (43, 86), (47, 83)],
            (245, 225, 214),
            (254, 231, 223),
        ),
        (
            [
                (63, 79),
                (67, 75),
                (72, 71),
                (81, 71),
                (87, 72),
                (89, 75),
                (87, 81),
                (83, 86),
                (78, 89),
                (70, 88),
                (66, 85),
            ],
            [(66, 79), (69, 81), (74, 82), (79, 81), (84, 78), (87, 75)],
            (248, 228, 217),
            (255, 230, 222),
        ),
    ]
    size = (head.width * 4, head.height * 4)
    painted = head.resize(size, Image.Resampling.BICUBIC)
    for outline, lashes, top, bottom in sockets:
        points = [(x * 4, y * 4) for x, y in outline]
        mask = contour_mask(size, [points]).filter(ImageFilter.GaussianBlur(2.2))
        bounds = mask.getbbox()
        lid = Image.new("RGBA", size)
        pen = ImageDraw.Draw(lid)
        for y in range(bounds[1], bounds[3]):
            t = (y - bounds[1]) / (bounds[3] - bounds[1])
            color = tuple(round(a + (b - a) * t) for a, b in zip(top, bottom, strict=True))
            pen.line((bounds[0], y, bounds[2], y), fill=(*color, 255))
        pen.line(
            [(x * 4, y * 4) for x, y in lashes], fill=(62, 43, 54, 255), width=6, joint="curve"
        )
        for x, y in (lashes[0], lashes[-1]):
            pen.ellipse((x * 4 - 2, y * 4 - 2, x * 4 + 2, y * 4 + 2), fill=(62, 43, 54, 255))
        painted = Image.composite(lid, painted, mask)
    return painted.resize(head.size, Image.Resampling.LANCZOS)


def clear_profile_shirt_sleeve(shirt):
    # Restore the torso behind the sleeve in the side illustration. The separate
    # sleeve texture will follow the arm, including when the cuff is lifted.
    edge = [
        (21, 16, 45),
        (36, 9, 54),
        (64, 14, 60),
        (96, 23, 62),
        (126, 26, 66),
        (151, 28, 70),
        (179, 36, 76),
        (205, 47, 81),
    ]
    mask = contour_mask(
        shirt.size, [[(a, y) for y, a, _ in edge] + [(b, y) for y, _, b in reversed(edge)]]
    )
    pixels = shirt.load()
    restored = shirt.copy()
    result = restored.load()
    for (top, a0, b0), (bottom, a1, b1) in zip(edge, edge[1:], strict=False):
        for y in range(top, bottom + 1):
            t = (y - top) / (bottom - top)
            left, right = round(a0 + (a1 - a0) * t), round(b0 + (b1 - b0) * t)
            back = pixels[max(0, left - 3), y]
            front = pixels[min(shirt.width - 1, right + 3), y]
            if front[3] < 128 or min(front[:3]) > 100:
                front = (42, 39, 44, 255)
            if back[3] < 128 or min(back[:3]) > 100:
                back = (35, 32, 38, 255)
            for x in range(left, right + 1):
                t = (x - left) / (right - left)
                color = tuple(
                    round(a + (b - a) * t) for a, b in zip(back[:3], front[:3], strict=True)
                )
                result[x, y] = (*color, pixels[x, y][3])
    result = Image.composite(restored, shirt, mask.filter(ImageFilter.GaussianBlur(1.75)))
    hem = ImageDraw.Draw(result)
    hem.polygon([(45, 202), (60, 203), (79, 201), (81, 206), (45, 206)], fill=(0, 0, 0, 0))
    hem.line([(44, 201), (56, 202), (67, 202), (78, 200)], fill=(186, 180, 172, 255))
    return result


def add_inner_top(atlas):
    top = clear_surrounding_alpha(rgba("makotsu-inner-top.webp"))
    front = [
        (435, 118),
        (437, 52),
        (587, 52),
        (592, 125),
        (622, 150),
        (707, 170),
        (695, 222),
        (679, 300),
        (659, 386),
        (641, 471),
        (632, 545),
        (664, 628),
        (703, 717),
        (746, 851),
        (705, 875),
        (639, 893),
        (480, 898),
        (332, 879),
        (276, 855),
        (313, 717),
        (353, 620),
        (381, 540),
        (371, 457),
        (349, 364),
        (327, 244),
        (309, 172),
        (406, 146),
    ]
    side = [
        (1040, 48),
        (1179, 62),
        (1179, 151),
        (1210, 153),
        (1241, 259),
        (1262, 294),
        (1284, 372),
        (1286, 449),
        (1247, 458),
        (1240, 542),
        (1241, 617),
        (1269, 722),
        (1298, 876),
        (1243, 899),
        (1111, 898),
        (1012, 880),
        (973, 855),
        (995, 751),
        (1042, 626),
        (1059, 540),
        (1048, 455),
        (1008, 338),
        (995, 233),
        (1010, 178),
        (1031, 131),
    ]
    front_box = (270, 50, 750, 900)
    resize_piece(
        atlas,
        "frontShirt",
        extract(top, [front], front_box),
        front_box,
        (512, 790, 0.222, 0.241, 0),
    )
    side_shirt = extract(top, [side], (971, 48, 1300, 901)).resize(
        (99, 206), Image.Resampling.LANCZOS
    )
    atlas.add("sideShirt", clear_profile_shirt_sleeve(side_shirt), -43, -179)

    sleeve = [
        (701, 168),
        (722, 172),
        (740, 209),
        (752, 283),
        (763, 380),
        (782, 487),
        (813, 604),
        (840, 715),
        (865, 836),
        (888, 939),
        (866, 956),
        (809, 964),
        (794, 913),
        (772, 830),
        (741, 704),
        (715, 601),
        (700, 533),
        (687, 454),
        (672, 382),
        (676, 323),
        (686, 241),
    ]
    source = extract(top, [sleeve], (650, 153, 894, 975))
    upper = straighten(source, [(0, 63, 10), (14, 68, 92), (101, 94, 394), (109, 99, 425)], 55, 36)
    fore = straighten(source, [(0, 97, 374), (7, 101, 405), (84, 194, 790), (90, 199, 813)], 56, 32)
    atlas.add("shirtUpperArm", joint_fade(upper, 6), -18, -14)
    atlas.add("shirtForearm", joint_fade(fore, 4, beginning=True), -16, -7)


def add_limbs(atlas, arms, legs):
    # The image sheets already contain separate upper, lower and end pieces.
    # Register their joint centers before compressing the texture atlas.
    rig_parts = [
        (
            "frontUpperArm",
            arms,
            [(0, 254, 44), (14, 250, 104), (101, 235, 445), (109, 233, 470)],
            72,
            35,
            14,
        ),
        (
            "sideUpperArm",
            arms,
            [(0, 266, 548), (14, 259, 608), (101, 246, 949), (109, 247, 981)],
            70,
            34,
            14,
        ),
        (
            "frontForearm",
            arms,
            [(0, 586, 63), (7, 585, 94), (84, 580, 436), (90, 580, 464)],
            56,
            27,
            7,
        ),
        (
            "sideForearm",
            arms,
            [(0, 593, 558), (7, 591, 591), (84, 585, 947), (90, 583, 976)],
            55,
            25,
            7,
        ),
        (
            "frontThigh",
            legs,
            [(0, 303, 38), (7, 303, 54), (137, 306, 430), (145, 306, 463)],
            91,
            53,
            7,
        ),
        (
            "sideThigh",
            legs,
            [(0, 304, 547), (7, 302, 568), (137, 304, 944), (145, 304, 976)],
            94,
            54,
            7,
        ),
        (
            "frontShin",
            legs,
            [(0, 771, 32), (9, 769, 73), (132, 764, 431), (141, 764, 465)],
            59,
            33,
            9,
        ),
        (
            "sideShin",
            legs,
            [(0, 769, 542), (9, 768, 583), (132, 753, 943), (141, 753, 976)],
            72,
            36,
            9,
        ),
    ]
    for name, source, knots, half, width, pivot in rig_parts:
        limb = straighten(source, knots, half, width)
        limb = joint_fade(limb, 6)
        if name.endswith(("Forearm", "Shin")):
            limb = joint_fade(limb, 4, beginning=True)
        atlas.add(name, limb, -width // 2, -pivot)
        if name.endswith(("Thigh", "Shin")):
            sock = ImageEnhance.Brightness(
                ImageEnhance.Color(limb.convert("RGB")).enhance(0.30)
            ).enhance(0.26)
            sock.putalpha(limb.getchannel("A"))
            atlas.add(name + "Stocking", sock, -width // 2, -pivot)

    hands = [
        ("frontHand", (842, 183, 1021, 488), (23, 37), (-10, -36)),
        ("sideHand", (884, 683, 967, 986), (16, 37), (-7, -36)),
        ("frontGrip", (1227, 184, 1353, 462), (22, 35), (-10, -34)),
        ("sideGrip", (1225, 684, 1337, 972), (18, 35), (-7, -34)),
    ]
    for name, box, size, (x, y) in hands:
        hand = arms.crop(box).rotate(180).resize(size, Image.Resampling.LANCZOS)
        atlas.add(name, joint_fade(hand, 4), x, y)

    feet = [
        ("frontFoot", (1181, 164, 1308, 464), (31, 36), (-15, -35)),
        ("sideFoot", (1123, 772, 1370, 975), (49, 35), (-16, -34)),
    ]
    for name, box, size, (x, y) in feet:
        foot = joint_fade(legs.crop(box).resize(size, Image.Resampling.LANCZOS), 5, beginning=True)
        atlas.add(name, foot, x, y)
        sock = ImageEnhance.Brightness(
            ImageEnhance.Color(foot.convert("RGB")).enhance(0.3)
        ).enhance(0.26)
        sock.putalpha(foot.getchannel("A"))
        atlas.add(name + "Stocking", sock, x, y)

    stocking = legs.crop((709, 32, 818, 463)).resize((28, 100), Image.Resampling.LANCZOS)
    shaded = ImageEnhance.Brightness(stocking.convert("RGB")).enhance(0.24)
    shaded.putalpha(stocking.getchannel("A"))
    atlas.add("stockings", shaded)


def main():
    front = rgba("makotsu-fitted-underwear.webp")
    sleepdress = rgba("makotsu-fitted-sleepdress.webp")
    profile = rgba("makotsu-fitted-profile.webp")
    arms = clear_surrounding_alpha(rgba("makotsu-nightwear-arms.webp"))
    legs = clear_surrounding_alpha(rgba("makotsu-nightwear-legs.webp"))
    atlas = Atlas()
    rear = Image.open(ROOM / "assets/objects/rig-sleepwear.webp").convert("RGBA")
    atlas.record_skirt("backSkirt", rear.crop((432, 0, 640, 472)), top=205)

    front_plane = (421, 620, 0.53, 0.54, 0.43)
    front_box = (312, 276, 533, 696)
    side_plane = (447, 484, 0.63, 0.62, 0.53)
    side_box = (376, 194, 527, 555)
    # The skin uses four independently placed regions. The dress and underwear
    # keep the same bind coordinates, so seams line up as each joint turns.
    front_partitions = [
        ("Pelvis", 552, 696),
        ("Waist", 482, 570),
        ("Chest", 325, 504),
        ("Neck", 276, 346),
    ]
    side_partitions = [
        ("Pelvis", 425, 555),
        ("Waist", 369, 442),
        ("Chest", 232, 385),
        ("Neck", 194, 251),
    ]
    split_body(
        atlas,
        "front",
        body_surface(front, FRONT_BODY, front_box, neck_fill=40),
        front_box,
        front_plane,
        front_partitions,
    )
    split_body(
        atlas,
        "back",
        body_surface(front, FRONT_BODY, front_box, back=True),
        front_box,
        front_plane,
        front_partitions,
    )
    split_body(
        atlas,
        "side",
        body_surface(profile, SIDE_BODY, side_box),
        side_box,
        side_plane,
        side_partitions,
    )
    pendant = [
        (396, 336),
        (402, 336),
        (420, 375),
        (430, 375),
        (445, 335),
        (450, 336),
        (434, 377),
        (440, 390),
        (434, 407),
        (417, 409),
        (408, 399),
        (409, 386),
        (416, 379),
    ]
    bra = garment(
        front,
        [FRONT_BRA, pendant],
        front_box,
        [[(409, 381), (434, 378), (441, 391), (433, 405), (413, 404), (407, 393)]],
    )
    resize_piece(atlas, "frontBra", bra, front_box, front_plane)
    resize_piece(
        atlas,
        "frontBriefs",
        garment(
            front,
            [FRONT_BRIEFS],
            front_box,
            [[(406, 594), (436, 594), (434, 628), (425, 651), (417, 651), (414, 627)]],
        ),
        front_box,
        front_plane,
    )
    resize_piece(atlas, "sideBra", garment(profile, [SIDE_BRA], side_box), side_box, side_plane)
    resize_piece(
        atlas, "sideBriefs", garment(profile, [SIDE_BRIEFS], side_box), side_box, side_plane
    )
    front_dress = garment(
        sleepdress,
        [FRONT_DRESS],
        front_box,
        [
            [
                (405, 410),
                (428, 408),
                (434, 429),
                (424, 444),
                (426, 489),
                (414, 489),
                (416, 443),
                (404, 432),
            ]
        ],
    )
    right_top = [(x + 640, y) for x, y in SIDE_DRESS]
    right_box = (side_box[0] + 640, side_box[1], side_box[2] + 640, side_box[3])
    side_bodice = garment(profile, [right_top], right_box)

    skirt_box = (250, 604, 618, 1214)
    front_skirt = garment(sleepdress, [FRONT_SKIRT], skirt_box)
    opening = [
        (466, 725),
        (471, 739),
        (479, 808),
        (481, 903),
        (482, 1022),
        (474, 1120),
        (462, 1196),
        (436, 1213),
        (442, 1101),
        (446, 982),
        (451, 874),
        (455, 799),
    ]
    alpha = front_skirt.getchannel("A")
    ImageDraw.Draw(alpha).polygon(
        [(x - skirt_box[0], y - skirt_box[1]) for x, y in opening], fill=0
    )
    front_skirt.putalpha(alpha)
    front_gown, front_gown_box = join_dress(
        sleepdress, front_dress, front_box, front_skirt, skirt_box
    )
    resize_piece(atlas, "frontDress", front_gown, front_gown_box, front_plane, skirt=True)
    right_skirt = [(x + 640, y) for x, y in SIDE_SKIRT]
    side_skirt_box = (990, 468, 1215, 976)
    side_skirt = garment(profile, [right_skirt], side_skirt_box)
    shifted_side = (side_plane[0] + 640, *side_plane[1:])
    side_gown, side_gown_box = join_dress(
        profile, side_bodice, right_box, side_skirt, side_skirt_box
    )
    resize_piece(atlas, "rightDress", side_gown, side_gown_box, shifted_side, skirt=True)
    slit = Image.new("L", side_skirt.size, 255)
    ImageDraw.Draw(slit).polygon(
        [(153, 232), (168, 396), (181, 508), (113, 508), (137, 370)], fill=0
    )
    side_skirt.putalpha(ImageChops.multiply(side_skirt.getchannel("A"), slit))
    side_gown, side_gown_box = join_dress(
        profile, side_bodice, right_box, side_skirt, side_skirt_box
    )
    resize_piece(atlas, "leftDress", side_gown, side_gown_box, shifted_side, skirt=True)

    front_head = extract(front, [FRONT_FACE], (323, 102, 550, 340)).resize(
        (124, 135), Image.Resampling.LANCZOS
    )
    atlas.add("frontHead", front_head, 223, 18)
    side_head = extract(profile, [SIDE_FACE], (333, 34, 511, 239)).resize(
        (106, 124), Image.Resampling.LANCZOS
    )
    atlas.add("sideHead", side_head, 281, 30)
    fringe = extract(front, FRONT_FRINGE, front_box)
    # Only the silvery strands within the traced foreground tufts are kept.
    alpha = Image.new("L", fringe.size)
    alpha.putdata([a if b >= r + 1 and g >= r else 0 for r, g, b, a in fringe.get_flattened_data()])
    fringe.putalpha(alpha)
    resize_piece(atlas, "frontFringe", fringe, front_box, front_plane)
    hair_box = (230, 235, 648, 636)
    hair = extract(front, FRONT_HAIR, hair_box)
    hair_pigment = Image.new("L", hair.size)
    hair_pigment.putdata(
        [
            a if b > r + 2 and g >= r - 4 and 59 < r < 248 else 0
            for r, g, b, a in hair.get_flattened_data()
        ]
    )
    hair.putalpha(hair_pigment)
    resize_piece(atlas, "frontHair", hair, hair_box, front_plane)

    add_limbs(atlas, arms, legs)

    loose = front_gown.crop(front_gown.getbbox())
    atlas.add("looseDress", loose.resize((104, 254), Image.Resampling.LANCZOS))
    atlas.add("frontHeadClosed", closed_eyes(front_head), 223, 18)
    add_inner_top(atlas)
    atlas.save()


if __name__ == "__main__":
    main()
