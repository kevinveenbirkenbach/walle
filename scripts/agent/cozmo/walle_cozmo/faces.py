from __future__ import annotations

import math
from collections.abc import Callable

from PIL import Image, ImageDraw

WIDTH, HEIGHT = 128, 64
LIT, DARK = 255, 0
ROWS = 32
FINE = 4
LEFT, RIGHT, MIDDLE = 38, 90, 32

Pen = ImageDraw.ImageDraw
Points = list[tuple[float, float]]


def _box(pen: Pen, x: float, y: float, half: tuple[float, float], fill: int) -> None:
    area = [(x - half[0]) * FINE, (y - half[1]) * FINE, (x + half[0]) * FINE, (y + half[1]) * FINE]
    pen.rounded_rectangle(area, radius=min(half) * 0.6 * FINE, fill=fill)


def _disc(pen: Pen, x: float, y: float, half: tuple[float, float], fill: int) -> None:
    pen.ellipse([(x - half[0]) * FINE, (y - half[1]) * FINE, (x + half[0]) * FINE, (y + half[1]) * FINE], fill=fill)


def _shape(pen: Pen, points: Points, fill: int) -> None:
    pen.polygon([(x * FINE, y * FINE) for x, y in points], fill=fill)


def _stroke(pen: Pen, points: Points, width: float) -> None:
    pen.line([(x * FINE, y * FINE) for x, y in points], fill=LIT, width=round(width * FINE), joint="curve")


def _arch(pen: Pen, x: float, y: float, half: tuple[float, float]) -> None:
    _disc(pen, x, y, half, LIT)
    _disc(pen, x, y + 9, (half[0] - 1, half[1]), DARK)


def _heart(pen: Pen, x: float, y: float, size: float) -> None:
    turns = [2 * math.pi * step / 60 for step in range(60)]
    points = [
        (
            x + size * math.sin(t) ** 3,
            y - size / 16 * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)),
        )
        for t in turns
    ]
    _shape(pen, points, LIT)


def _neutral(pen: Pen) -> None:
    _box(pen, LEFT, MIDDLE, (13, 20), LIT)
    _box(pen, RIGHT, MIDDLE, (13, 20), LIT)


def _happy(pen: Pen) -> None:
    _arch(pen, LEFT, MIDDLE, (17, 18))
    _arch(pen, RIGHT, MIDDLE, (17, 18))


def _laughing(pen: Pen) -> None:
    _stroke(pen, [(22, 10), (46, 20), (22, 30)], 5)
    _stroke(pen, [(106, 10), (82, 20), (106, 30)], 5)
    _disc(pen, 64, 42, (22, 18), LIT)
    _box(pen, 64, 32, (26, 10), DARK)


def _love(pen: Pen) -> None:
    _heart(pen, LEFT, MIDDLE, 19)
    _heart(pen, RIGHT, MIDDLE, 19)


def _wink(pen: Pen) -> None:
    _box(pen, LEFT, MIDDLE, (13, 20), LIT)
    _box(pen, RIGHT, 38, (17, 4), LIT)


def _surprised(pen: Pen) -> None:
    for x in (LEFT, RIGHT):
        _disc(pen, x, MIDDLE, (21, 28), LIT)
        _disc(pen, x, MIDDLE, (9, 12), DARK)


def _sad(pen: Pen) -> None:
    _neutral(pen)
    _shape(pen, [(20, 8), (54, 8), (54, 12), (20, 34)], DARK)
    _shape(pen, [(108, 8), (74, 8), (74, 12), (108, 34)], DARK)
    _disc(pen, 17, 49, (4, 9), LIT)


def _sleepy(pen: Pen) -> None:
    _box(pen, 30, 48, (16, 4), LIT)
    _box(pen, 74, 48, (16, 4), LIT)
    _stroke(pen, [(98, 6), (118, 6), (98, 28), (118, 28)], 4)
    _stroke(pen, [(84, 22), (95, 22), (84, 36), (95, 36)], 3)


def _confused(pen: Pen) -> None:
    _box(pen, 30, MIDDLE, (13, 20), LIT)
    _box(pen, 70, 40, (13, 8), LIT)
    _stroke(pen, [(98, 18), (100, 9), (109, 6), (118, 10), (118, 20), (109, 28), (108, 38)], 5)
    _disc(pen, 108, 52, (4, 5), LIT)


def _dinner(pen: Pen) -> None:
    _disc(pen, 64, MIDDLE, (27, 27), LIT)
    _disc(pen, 64, MIDDLE, (22, 22), DARK)
    _disc(pen, 64, MIDDLE, (14, 14), LIT)
    for x in (14, 21, 28):
        _stroke(pen, [(x, 5), (x, 22)], 3)
    _box(pen, 21, 24, (8, 5), LIT)
    _box(pen, 21, 42, (3, 18), LIT)
    _shape(pen, [(102, 5), (112, 5), (116, 16), (116, 34), (102, 34)], LIT)
    _box(pen, 106, 46, (3, 14), LIT)


def _camera(pen: Pen) -> None:
    _box(pen, 64, 12, (14, 7), LIT)
    _box(pen, 64, 36, (40, 22), LIT)
    _disc(pen, 64, 36, (17, 17), DARK)
    _disc(pen, 64, 36, (10, 10), LIT)
    _disc(pen, 95, 23, (4, 4), DARK)


NEUTRAL = "neutral"
CAMERA = "camera"
FACES: dict[str, Callable[[Pen], None]] = {
    NEUTRAL: _neutral,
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
SCREENS = {**FACES, CAMERA: _camera}


def _sign(pen: Pen) -> None:
    _shape(pen, [(0, 0), (28, 0), (28, 19), (0, 19)], DARK)
    _shape(pen, [(7, 0), (16, 0), (16, 4), (7, 4)], LIT)
    _shape(pen, [(0, 4), (24, 4), (24, 16), (0, 16)], LIT)
    _disc(pen, 12, 10, (5, 5), DARK)


def draw(name: str) -> Image.Image:
    """Args:
        name: one of FACES, or CAMERA for the sign that says the camera is on.

    Returns:
        The face in black and white, 128 wide and 32 high: the screen has 64 rows and shows every other one.
    """
    return _screen(SCREENS[name])


def draw_watched(name: str) -> Image.Image:
    """Args:
        name: one of FACES.

    Returns:
        The same face with a small camera above its eyes, for the time the camera is on.
    """
    return _screen(SCREENS[name], _sign)


def _screen(*painters: Callable[[Pen], None]) -> Image.Image:
    fine = Image.new("L", (WIDTH * FINE, HEIGHT * FINE), 0)
    for paint in painters:
        paint(ImageDraw.Draw(fine))
    small = fine.resize((WIDTH, ROWS), Image.Resampling.BOX)
    return small.point(lambda value: LIT if value >= 128 else DARK).convert("1")
