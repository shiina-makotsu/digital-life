"""Register pinch, hook and relaxed glove poses around the same wrist."""

import argparse
import io
from pathlib import Path

import numpy as np
from makotsu_parts import island, source
from PIL import Image, ImageDraw

ROOM = Path(__file__).resolve().parents[1] / "room"
ATLAS = ROOM / "assets" / "objects" / "rig-hand-grips.webp"


def relaxed_glove(width, height):
    # Fingers settle close together with the thumb resting alongside the palm.
    ratio = 4
    drawing = Image.new("RGBA", (width * ratio, height * ratio))
    draw = ImageDraw.Draw(drawing)

    def polygon(points, color):
        draw.polygon([(x * ratio, y * ratio) for x, y in points], fill=color)

    polygon(
        [
            (43, 123),
            (43, 104),
            (39, 91),
            (36, 78),
            (33, 68),
            (33, 63),
            (36, 60),
            (39, 61),
            (43, 68),
            (47, 75),
            (45, 56),
            (45, 46),
            (47, 39),
            (51, 37),
            (54, 40),
            (54, 34),
            (57, 29),
            (61, 30),
            (64, 34),
            (66, 34),
            (70, 39),
            (71, 47),
            (75, 50),
            (77, 58),
            (77, 70),
            (76, 84),
            (72, 98),
            (69, 110),
            (69, 123),
        ],
        "#202026",
    )
    polygon(
        [
            (45, 122),
            (45, 103),
            (41, 90),
            (37, 77),
            (35, 66),
            (36, 63),
            (39, 65),
            (44, 74),
            (49, 81),
            (49, 63),
            (47, 53),
            (47, 45),
            (50, 40),
            (52, 42),
            (54, 58),
            (56, 63),
            (56, 41),
            (57, 34),
            (60, 32),
            (62, 37),
            (63, 54),
            (65, 62),
            (65, 39),
            (68, 40),
            (70, 53),
            (72, 62),
            (72, 52),
            (74, 54),
            (75, 62),
            (75, 75),
            (71, 94),
            (67, 107),
            (67, 122),
        ],
        "#34343c",
    )
    polygon(
        [
            (44, 86),
            (50, 88),
            (52, 81),
            (51, 65),
            (54, 68),
            (56, 84),
            (60, 77),
            (60, 59),
            (62, 65),
            (62, 82),
            (65, 78),
            (68, 67),
            (69, 75),
            (65, 89),
            (60, 96),
            (57, 111),
            (58, 122),
            (46, 122),
            (46, 103),
        ],
        "#2b2c34",
    )
    return drawing.resize((width, height), Image.Resampling.LANCZOS)


def build():
    art = source("hands")
    width, height = 112, 140
    atlas = Image.new("RGBA", (4 * width, 3 * height))
    for row, bounds in enumerate(((0, 445), (446, 887))):
        for column in range(4):
            glove = island(art, (column * 443, bounds[0], (column + 1) * 443, bounds[1]))
            glove.thumbnail((99, 113), Image.Resampling.LANCZOS)
            alpha = np.asarray(glove.getchannel("A"))
            wrist = np.where(alpha[-9:, :] > 100)[1]
            center = int(np.median(wrist)) if len(wrist) else glove.width // 2
            atlas.alpha_composite(
                glove, (column * width + 56 - center, row * height + 122 - glove.height)
            )
    atlas.alpha_composite(relaxed_glove(width, height), (0, 2 * height))
    stream = io.BytesIO()
    atlas.save(stream, "WEBP", lossless=True, method=6)
    return stream.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = build()
    if args.check:
        if ATLAS.read_bytes() != data:
            raise SystemExit("The glove atlas differs from the source poses")
    else:
        ATLAS.write_bytes(data)
