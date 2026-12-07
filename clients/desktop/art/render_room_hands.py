"""Register separate pinch and hook glove poses around the wrist."""

import argparse
import io
from pathlib import Path

import numpy as np
from PIL import Image

from makotsu_parts import island, source

ROOM = Path(__file__).resolve().parents[1] / "room"
ATLAS = ROOM / "assets" / "objects" / "rig-hand-grips.webp"


def build():
    art = source("hands")
    width, height = 112, 140
    atlas = Image.new("RGBA", (4 * width, 2 * height))
    for row, bounds in enumerate(((0, 445), (446, 887))):
        for column in range(4):
            glove = island(art, (column * 443, bounds[0], (column + 1) * 443, bounds[1]))
            glove.thumbnail((99, 113), Image.Resampling.LANCZOS)
            alpha = np.asarray(glove.getchannel("A"))
            wrist = np.where(alpha[-9:, :] > 100)[1]
            center = int(np.median(wrist)) if len(wrist) else glove.width // 2
            atlas.alpha_composite(glove, (column * width + 56 - center, row * height + 122 - glove.height))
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
