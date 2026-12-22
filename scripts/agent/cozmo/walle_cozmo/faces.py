from __future__ import annotations

import math
from collections.abc import Callable

from PIL import Image, ImageDraw

WIDTH, HEIGHT = 128, 64
ROWS = 32
FINE = 4
LEFT, RIGHT, MIDDLE = 38, 90, 32

Pen = ImageDraw.ImageDraw
Points = list[tuple[float, float]]


def _box(pen: Pen, x: float, y: float, half: tuple[float, float], fill: int = 255) -> None:
    area = [(x - half[0]) * FINE, (y - half[1]) * FINE, (x + half[0]) * FINE, (y + half[1]) * FINE]
    pen.rounded_rectangle(area, radius=min(half) * 0.6 * FINE, fill=fill)


def _disc(pen: Pen, x: float, y: float, half: tuple[float, float], fill: int = 255) -> None:
    pen.ellipse([(x - half[0]) * FINE, (y - half[1]) * FINE, (x + half[0]) * FINE, (y + half[1]) * FINE], fill=fill)


def _shape(pen: Pen, points: Points, fill: int = 255) -> None:
    pen.polygon([(x * FINE, y * FINE) for x, y in points], fill=fill)


def _stroke(pen: Pen, points: Points, width: float) -> None:
    pen.line([(x * FINE, y * FINE) for x, y in points], fill=255, width=round(width * FINE), joint="curve")


def _arch(pen: Pen, x: float, y: float, half: tuple[float, float]) -> None:
    _disc(pen, x, y, half)
    _disc(pen, x, y + 9, (half[0] - 1, half[1]), fill=0)


def _heart(pen: Pen, x: float, y: float, size: float) -> None:
    turns = [2 * math.pi * step / 60 for step in range(60)]
    points = [
        (
            x + size * math.sin(t) ** 3,
            y - size / 16 * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)),
        )
        for t in turns
    ]
    _shape(pen, points)


def _neutral(pen: Pen) -> None:
    _box(pen, LEFT, MIDDLE, (13, 20))
    _box(pen, RIGHT, MIDDLE, (13, 20))


def _happy(pen: Pen) -> None:
    _arch(pen, LEFT, MIDDLE, (17, 18))
    _arch(pen, RIGHT, MIDDLE, (17, 18))


def _laughing(pen: Pen) -> None:
    _stroke(pen, [(22, 10), (46, 20), (22, 30)], 5)
    _stroke(pen, [(106, 10), (82, 20), (106, 30)], 5)
    _disc(pen, 64, 42, (22, 18))
    _box(pen, 64, 32, (26, 10), fill=0)


def _love(pen: Pen) -> None:
    _heart(pen, LEFT, MIDDLE, 19)
    _heart(pen, RIGHT, MIDDLE, 19)


def _wink(pen: Pen) -> None:
    _box(pen, LEFT, MIDDLE, (13, 20))
    _box(pen, RIGHT, 38, (17, 4))


def _surprised(pen: Pen) -> None:
    for x in (LEFT, RIGHT):
        _disc(pen, x, MIDDLE, (21, 28))
        _disc(pen, x, MIDDLE, (9, 12), fill=0)


def _sad(pen: Pen) -> None:
    _neutral(pen)
    _shape(pen, [(20, 8), (54, 8), (54, 12), (20, 34)], fill=0)
    _shape(pen, [(108, 8), (74, 8), (74, 12), (108, 34)], fill=0)
    _disc(pen, 17, 49, (4, 9))


def _sleepy(pen: Pen) -> None:
    _box(pen, 30, 48, (16, 4))
    _box(pen, 74, 48, (16, 4))
    _stroke(pen, [(98, 6), (118, 6), (98, 28), (118, 28)], 4)
    _stroke(pen, [(84, 22), (95, 22), (84, 36), (95, 36)], 3)


def _confused(pen: Pen) -> None:
    _box(pen, 30, MIDDLE, (13, 20))
    _box(pen, 70, 40, (13, 8))
    _stroke(pen, [(98, 18), (100, 9), (109, 6), (118, 10), (118, 20), (109, 28), (108, 38)], 5)
    _disc(pen, 108, 52, (4, 5))


def _dinner(pen: Pen) -> None:
    _disc(pen, 64, MIDDLE, (27, 27))
    _disc(pen, 64, MIDDLE, (22, 22), fill=0)
    _disc(pen, 64, MIDDLE, (14, 14))
    for x in (14, 21, 28):
        _stroke(pen, [(x, 5), (x, 22)], 3)
    _box(pen, 21, 24, (8, 5))
    _box(pen, 21, 42, (3, 18))
    _shape(pen, [(102, 5), (112, 5), (116, 16), (116, 34), (102, 34)])
    _box(pen, 106, 46, (3, 14))


FACES: dict[str, Callable[[Pen], None]] = {
    "neutral": _neutral,
    "happy": _happy,
    "laughing": _laughing,
    "love": _love,
    "wink": _wink,
    "surprised": _surprised,
    "sad": _sad,
    "sleepy": _sleepy,
    "confused": _confused,
    "dinner": _dinner,
}


def draw(name: str) -> Image.Image:
    """Args:
        name: one of FACES.

    Returns:
        The face in black and white, 128 wide and 32 high: the screen has 64 rows and shows every other one.
    """
    fine = Image.new("L", (WIDTH * FINE, HEIGHT * FINE), 0)
    FACES[name](ImageDraw.Draw(fine))
    small = fine.resize((WIDTH, ROWS), Image.Resampling.BOX)
    return small.point(lambda value: 255 if value >= 128 else 0).convert("1")
