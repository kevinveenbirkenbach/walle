from collections.abc import Callable
from dataclasses import dataclass

WIDTH, HEIGHT = 1080, 1350
MARGIN = 90
ROOM = WIDTH - 2 * MARGIN
HEAD_TOP, HEAD_HEIGHT, HEAD_SIZES = 250, 330, (76, 68, 60, 52, 46, 40)
TEXT_TOP, TEXT_HEIGHT, TEXT_SIZES = 620, 560, (54, 50, 46, 42, 38, 34)
FOOT_TOP, FOOT_SIZE = 1245, 30
SPACING = 1.32
PALETTES = (
    ("#12343b", "#e1b382", "#ffffff"),
    ("#2d2a55", "#ffb86b", "#ffffff"),
    ("#1f4d3a", "#f4d35e", "#ffffff"),
    ("#6b2737", "#f6c5af", "#ffffff"),
)


class Unfit(ValueError):
    pass


@dataclass(frozen=True)
class Box:
    corners: tuple
    radius: int
    colour: str


@dataclass(frozen=True)
class Words:
    place: tuple
    text: str
    size: int
    colour: str


@dataclass(frozen=True)
class Look:
    palette: tuple
    sign: str
    measure: Callable[[str, int], float]


def wrap(text: str, size: int, measure) -> list[str]:
    lines = []
    for word in text.split():
        joined = f"{lines[-1]} {word}" if lines else word
        if lines and measure(joined, size) <= ROOM:
            lines[-1] = joined
        else:
            lines.append(word)
    return lines


def fit(text: str, sizes: tuple, height: int, measure) -> tuple[int, list[str]]:
    """Returns:
        The largest size at which the text fits, and its lines.

    Raises:
        Unfit: it fits at no size.
    """
    for size in sizes:
        lines = wrap(text, size, measure)
        if max(measure(line, size) for line in lines) <= ROOM and len(lines) * size * SPACING <= height:
            return size, lines
    raise Unfit("the text does not fit on the card")


def face(colour: str, ground: str) -> list[Box]:
    left, top = MARGIN, 80
    return [
        Box((left, top, left + 150, top + 110), 28, colour),
        Box((left + 24, top + 30, left + 64, top + 76), 18, ground),
        Box((left + 86, top + 30, left + 126, top + 76), 18, ground),
        Box((left + 69, top - 28, left + 81, top), 4, colour),
    ]


def dots(number: int, total: int, palette: tuple) -> list[Box]:
    _, accent, light = palette
    first = WIDTH - MARGIN - total * 30 + 12
    return [
        Box((first + place * 30, 130, first + place * 30 + 18, 148), 9, accent if place == number - 1 else light)
        for place in range(total)
    ]


def page(card: dict, number: int, total: int, look: Look) -> list:
    """Args:
        card: head and text.
        number: its place, from 1.
        total: how many cards there are.
        look: colours, the line that says who made it, and how wide a text is.

    Returns:
        What to draw on the empty ground, in this order.
    """
    ground, accent, light = look.palette
    head_size, head = fit(card["head"], HEAD_SIZES, HEAD_HEIGHT, look.measure)
    text_size, text = fit(card["text"], TEXT_SIZES, TEXT_HEIGHT, look.measure)
    rows = [(HEAD_TOP, head_size, accent, head), (TEXT_TOP, text_size, light, text)]
    words = [
        Words((MARGIN, top + round(place * size * SPACING)), line, size, colour)
        for top, size, colour, lines in rows
        for place, line in enumerate(lines)
    ]
    foot = Words((MARGIN, FOOT_TOP), f"{look.sign}  ·  {number}/{total}", FOOT_SIZE, accent)
    rule = Box((MARGIN, FOOT_TOP - 30, WIDTH - MARGIN, FOOT_TOP - 26), 0, accent)
    return [*face(accent, ground), *dots(number, total, look.palette), *words, rule, foot]


def palette(name: str) -> tuple:
    return PALETTES[int(name, 16) % len(PALETTES)]
