"""Cut the painted sleepwear into textures for the existing room rig."""

from pathlib import Path

from PIL import Image, ImageDraw

ART = Path(__file__).resolve().parent
OBJECTS = ART.parent / "room" / "assets" / "objects"


def cut(sheet, bounds, size, outline=None):
    piece = sheet.crop(bounds)
    if outline:
        mask = Image.new("L", piece.size)
        ImageDraw.Draw(mask).polygon([(x - bounds[0], y - bounds[1]) for x, y in outline], fill=255)
        piece = Image.composite(piece, Image.new("RGBA", piece.size), mask)
    return piece.resize(size, Image.Resampling.LANCZOS)


def skin(width, height):
    image = Image.new("RGBA", (width, height))
    for x in range(1, width - 1):
        shine = 1 - abs(x / width - 0.44) * 1.52
        colour = (round(184 + 55 * shine), round(139 + 65 * shine), round(132 + 65 * shine), 255)
        ImageDraw.Draw(image).line((x, 0, x, height - 1), fill=colour)
    return image


def main():
    sheet = Image.open(ART / "sources" / "makotsu-sleepwear.webp").convert("RGBA")
    atlas = Image.new("RGBA", (512, 278))
    atlas.paste(cut(sheet, (353, 82, 605, 462), (118, 186)), (0, 0))
    top = [
        (873, 434),
        (906, 304),
        (917, 246),
        (922, 195),
        (902, 93),
        (927, 69),
        (958, 42),
        (974, 30),
        (1033, 29),
        (1066, 56),
        (1107, 81),
        (1094, 111),
        (1084, 197),
        (1085, 260),
        (1106, 343),
        (1130, 433),
        (1106, 450),
        (1006, 459),
        (910, 453),
    ]
    atlas.paste(cut(sheet, (873, 27, 1133, 459), (126, 205), top), (122, 0))
    atlas.paste(cut(sheet, (1010, 455, 1120, 999), (47, 258)), (253, 0))
    atlas.paste(cut(sheet, (480, 460, 606, 570), (49, 77)), (0, 191))
    sleeve = (1068, 102, 1177, 430, 1250, 398, 1112, 80)
    atlas.paste(
        sheet.transform((42, 199), Image.Transform.QUAD, sleeve, Image.Resampling.BICUBIC), (305, 0)
    )
    atlas.paste(skin(29, 199), (352, 0))
    atlas.paste(skin(42, 257), (387, 0))
    atlas.save(OBJECTS / "rig-sleepwear.webp", lossless=True)

    gloves = Image.open(OBJECTS / "rig-hand-grips.webp").convert("RGBA")
    bare = [
        (round(145 + 0.43 * r), round(106 + 0.45 * r), round(104 + 0.43 * r), a)
        for r, _, _, a in gloves.getdata()
    ]
    gloves.putdata(bare)
    gloves.save(OBJECTS / "rig-bare-hands.webp", lossless=True)


if __name__ == "__main__":
    main()
