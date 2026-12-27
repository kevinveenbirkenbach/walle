from functools import cache
from pathlib import Path

import layout
from PIL import Image, ImageDraw, ImageFont

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


@cache
def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, size)


def measure(text: str, size: int) -> float:
    return font(size).getlength(text)


def paint(parts: list, ground: str, path: Path) -> None:
    picture = Image.new("RGB", (layout.WIDTH, layout.HEIGHT), ground)
    pen = ImageDraw.Draw(picture)
    for part in parts:
        if isinstance(part, layout.Box):
            pen.rounded_rectangle(part.corners, part.radius, fill=part.colour)
        else:
            pen.text(part.place, part.text, font=font(part.size), fill=part.colour)
    picture.save(path, "JPEG", quality=90)


def draw(folder: Path, name: str, cards: list[dict], sign: str) -> list[dict]:
    """Args:
        folder: gets one JPEG per card.
        name: the id of the question; it chooses the colours.
        cards: head, text and alt of each card, the cover first.
        sign: the line on each card that says an AI agent made it.

    Returns:
        file and alt of each picture.
    """
    look = layout.Look(layout.palette(name), sign, measure)
    pages = [layout.page(card, number, len(cards), look) for number, card in enumerate(cards, 1)]
    folder.mkdir(parents=True, exist_ok=True)
    drawn = []
    for number, (card, parts) in enumerate(zip(cards, pages, strict=True), 1):
        path = folder / f"{number:02}.jpg"
        paint(parts, look.palette[0], path)
        drawn.append({"file": str(path), "alt": card["alt"]})
    return drawn
