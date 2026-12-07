"""Build the washroom plate and the separate fixtures used in the mirror."""

import argparse
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ART = Path(__file__).resolve().parent
OBJECTS = ART.parent / "room" / "assets" / "objects"
RESAMPLE = Image.Resampling.LANCZOS


def rgba(source, polygon, crop):
    result = source.convert("RGBA")
    mask = Image.new("L", source.size)
    ImageDraw.Draw(mask).polygon(polygon, fill=255)
    result.putalpha(mask)
    return result.crop(crop)


def render():
    original = Image.open(ART / "sources" / "bathroom-original.webp")
    walls = Image.open(ART / "sources" / "bathroom-wall.webp").convert("RGBA")
    rail = original.crop((1122, 373, 1329, 394)).convert("RGBA")
    alpha = Image.new("L", rail.size)
    ImageDraw.Draw(alpha).rounded_rectangle(
        (4, 2, rail.width - 5, rail.height - 3), radius=6, fill=255
    )
    rail.putalpha(alpha.filter(ImageFilter.GaussianBlur(1)))
    walls.alpha_composite(rail.resize((178, 19), RESAMPLE), (1125, 546))

    mirror = Image.open(ART / "sources" / "bathroom-mirror-original.webp").convert("RGBA")
    mask = Image.new("L", original.size)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((425, 78, 1005, 433), radius=5, fill=255)
    draw.rounded_rectangle((508, 11, 916, 75), radius=19, fill=255)
    mirror.putalpha(mask.filter(ImageFilter.GaussianBlur(4)))
    mirror = mirror.crop((420, 0, 1020, 450))

    cabinet_source = original.copy()
    # Continue the slab under the independently moving bowl and faucet.
    seam = original.crop((912, 517, 1025, 546)).resize((331, 29), RESAMPLE)
    cabinet_source.paste(seam, (542, 517))
    vanity = rgba(
        cabinet_source,
        [(226, 546), (268, 516), (1068, 516), (1098, 546), (1098, 807), (1084, 813), (228, 813)],
        (224, 516, 1102, 813),
    ).resize((725, 195), RESAMPLE)
    bowl = rgba(
        original,
        [
            (549, 486),
            (571, 476),
            (622, 472),
            (729, 472),
            (784, 478),
            (807, 487),
            (806, 496),
            (794, 523),
            (771, 540),
            (729, 545),
            (620, 545),
            (576, 536),
            (560, 516),
        ],
        (548, 471, 809, 548),
    ).resize((229, 57), RESAMPLE)
    tap = rgba(
        original,
        [
            (715, 441),
            (722, 417),
            (738, 399),
            (755, 391),
            (772, 390),
            (787, 395),
            (801, 405),
            (811, 422),
            (812, 480),
            (845, 480),
            (854, 483),
            (854, 497),
            (812, 498),
            (813, 527),
            (808, 532),
            (792, 531),
            (790, 477),
            (790, 425),
            (784, 412),
            (774, 406),
            (759, 404),
            (745, 410),
            (735, 422),
            (728, 445),
        ],
        (711, 389, 855, 534),
    ).resize((126, 106), RESAMPLE)
    fixtures = Image.new("RGBA", original.size)
    fixtures.alpha_composite(vanity, (294, 647))
    fixtures.alpha_composite(bowl, (553, 617))
    fixtures.alpha_composite(tap, (693, 562))
    return {
        "bath-plate": walls.convert("RGB"),
        "bath-mirror": mirror,
        "bath-fixtures": fixtures,
        "bath-vanity": vanity,
        "bath-basin": bowl,
        "bath-tap": tap,
        "washcloth-rail": rail.resize((76, 15), RESAMPLE),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for name, image in render().items():
        stream = io.BytesIO()
        image.save(stream, "WEBP", quality=94, method=6)
        path = OBJECTS / f"{name}.webp"
        if args.check:
            if path.read_bytes() != stream.getvalue():
                raise SystemExit(f"{name} differs from its source art")
        else:
            path.write_bytes(stream.getvalue())


if __name__ == "__main__":
    main()
