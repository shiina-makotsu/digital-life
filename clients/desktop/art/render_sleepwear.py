"""Pack the approved costume views into the bedroom character's texture atlas."""

from pathlib import Path

from PIL import Image, ImageDraw

ART = Path(__file__).resolve().parent
SOURCES = ART / "sources"
OBJECTS = ART.parent / "room" / "assets" / "objects"

# Register each strip to the same strap, waistband and hem heights across views.
DRESS_VIEWS = ((88, 22, 570, 1007), (615, 22, 915, 1007), (970, 22, 1445, 1007))
BRA_VIEWS = ((29, 10, 591, 558), (621, 10, 925, 558), (971, 10, 1516, 558))
BRIEF_VIEWS = ((11, 644, 603, 973), (633, 627, 934, 968), (971, 642, 1515, 972))


def trim(image: Image.Image, box: tuple[int, int, int, int], *, flip: bool = False) -> Image.Image:
    view = image.crop(box)
    alpha = view.getchannel("A").point(lambda value: value if value >= 9 else 0)
    left, _, right, _ = alpha.getbbox()
    view.putalpha(alpha)
    region = view.crop((left, 0, right, view.height))
    return region.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if flip else region


def skin(width: int, height: int) -> Image.Image:
    image = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(image)
    for x in range(1, width - 1):
        light = 1 - abs(x / width - 0.44) * 1.52
        color = (round(184 + 55 * light), round(139 + 65 * light), round(132 + 65 * light), 255)
        draw.line((x, 0, x, height - 1), fill=color)
    return image


def main() -> None:
    dress = Image.open(SOURCES / "makotsu-nightdress.webp").convert("RGBA")
    underwear = Image.open(SOURCES / "makotsu-intimates.webp").convert("RGBA")
    right = Image.open(SOURCES / "makotsu-nightdress-right.webp").convert("RGBA")
    atlas = Image.new("RGBA", (864, 774))
    for image, boxes, y, height in (
        (dress, DRESS_VIEWS, 0, 472),
        (underwear, BRA_VIEWS, 480, 172),
        (underwear, BRIEF_VIEWS, 660, 110),
    ):
        for index, box in enumerate(boxes):
            piece = trim(image, box, flip=index == 1)
            atlas.paste(piece.resize((208, height), Image.Resampling.LANCZOS), (216 * index, y))
    right_box = right.getchannel("A").point(lambda value: value if value >= 9 else 0).getbbox()
    atlas.paste(trim(right, right_box).resize((208, 472), Image.Resampling.LANCZOS), (648, 0))
    atlas.paste(skin(29, 199), (648, 480))
    atlas.paste(skin(42, 257), (688, 480))
    atlas.save(OBJECTS / "rig-sleepwear.webp", quality=94, alpha_quality=100, method=6)

    gloves = Image.open(OBJECTS / "rig-hand-grips.webp").convert("RGBA")
    gloves.putdata(
        [
            (round(191 + 0.55 * r), round(143 + 0.66 * r), round(137 + 0.64 * r), a)
            for r, _, _, a in gloves.get_flattened_data()
        ]
    )
    gloves.save(OBJECTS / "rig-bare-hands.webp", lossless=True)


if __name__ == "__main__":
    main()
