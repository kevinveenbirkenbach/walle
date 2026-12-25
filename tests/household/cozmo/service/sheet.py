from collections.abc import Iterator
from pathlib import Path

from PIL import Image, ImageDraw
from walle_cozmo import faces

SHEET = Path(__file__).resolve().parents[4] / "docs" / "look" / "cozmo-faces.png"
SCALE, COLUMNS, GAP, LABEL = 3, 4, 20, 50
WIDE, HIGH = faces.WIDTH * SCALE, faces.HEIGHT * SCALE


def shown() -> dict[str, Image.Image]:
    return {name: faces.draw(name) for name in faces.SCREENS} | {"happy, camera on": faces.draw_watched("happy")}


def tiles() -> Iterator[tuple[str, tuple[int, int, int, int]]]:
    """Returns:
        The name of each screen and its place on the contact sheet.
    """
    for index, name in enumerate(shown()):
        x = GAP + index % COLUMNS * (WIDE + GAP)
        y = GAP + index // COLUMNS * (HIGH + LABEL)
        yield name, (x, y, x + WIDE, y + HIGH)


def screen(name: str) -> Image.Image:
    rows = shown()[name].convert("L").resize((faces.WIDTH, faces.HEIGHT), Image.Resampling.NEAREST)
    return rows.resize((WIDE, HIGH), Image.Resampling.NEAREST)


def main() -> None:
    last = list(tiles())[-1][1]
    sheet = Image.new("L", (GAP + COLUMNS * (WIDE + GAP), last[3] + LABEL), 90)
    pen = ImageDraw.Draw(sheet)
    for name, place in tiles():
        sheet.paste(screen(name), place)
        pen.text((place[0], place[3] + 5), name, fill=255, font_size=24)
    sheet.save(SHEET, optimize=True)


if __name__ == "__main__":
    main()
