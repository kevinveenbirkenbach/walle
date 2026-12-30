from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from . import paint
from .timeline import HOUR, WIDTH, ZONE

HOURS, DAYS = 24, 7
UNREADABLE, UNTRACKED = "nicht lesbar", "nicht erfasst"
LEFT, CELL, LANE, HEAD = 440, 42, 46, 116
WEEK = LEFT + HOURS * CELL + 24
PEER = 2 * LANE + 22
SHADES = {"in": ("#cdeee6", "#7fd1c0", "#0f766e"), "out": ("#dbeafe", "#93b4f5", "#1d4ed8")}
STEPS = (3, 10)


@dataclass(frozen=True)
class Lane:
    """
    Args:
        times: The moments, in seconds and in order.
        gap: Why there are none to show, or "".
    """

    times: tuple
    gap: str

    def between(self, start, end):
        return bisect_left(self.times, end) - bisect_left(self.times, start)


@dataclass(frozen=True)
class Peer:
    """
    Args:
        name: The neutral name of the counterpart.
        note: What is counted.
        received: What came in.
        sent: What went out.
    """

    name: str
    note: str
    received: Lane
    sent: Lane


def first_day(until):
    """
    Args:
        until: The end of the picture.

    Returns:
        The seven midnights in Berlin the summary starts from.
    """
    today = datetime.fromtimestamp(until, ZONE).date()
    days = [today - timedelta(days=back) for back in range(DAYS - 1, -1, -1)]
    return [datetime.combine(day, time(), ZONE).timestamp() for day in days]


def cells(canvas, lane, way, area):
    hours, until, y = area
    for number, hour in enumerate(hours):
        amount = lane.between(hour, min(hour + HOUR, until))
        x = LEFT + number * CELL
        if not amount:
            canvas.add("circle", cx=x + CELL / 2, cy=y + LANE / 2, r=2, fill="#9aa5b1")
            continue
        shade = sum(amount >= step for step in STEPS)
        canvas.box((x + 1, y + 3, CELL - 2, LANE - 6), rx=7, fill=SHADES[way][shade])
        look = {"text_anchor": "middle", "font_weight": "bold", "fill": "#ffffff" if shade == len(STEPS) else paint.INK}
        canvas.text((x + CELL / 2, y + 31), str(amount), 20, **look)


def week(canvas, lane, way, area):
    days, until, y = area
    ends = [*days[1:], until]
    amounts = [lane.between(start, end) for start, end in zip(days, ends, strict=True)]
    top = max([1, *amounts])
    for number, amount in enumerate(amounts):
        height = max(amount / top * (LANE - 14), 2)
        look = {"fill": SHADES[way][-1] if amount else paint.FAINT}
        canvas.box((WEEK + number * 22, y + LANE - 7 - height, 16, height), **look)
    canvas.text((WEEK + DAYS * 22 + 12, y + 32), str(sum(amounts)), 24, font_weight="bold")


def stripe(canvas, lane, way, area):
    hours, days, until, y = area
    words = "↓ empfangen" if way == "in" else "↑ gesendet"
    canvas.text((LEFT - 16, y + 30), words, 20, fill=SHADES[way][-1], text_anchor="end")
    if lane.gap:
        canvas.box((LEFT, y + 5, WIDTH - LEFT - 30, LANE - 10), rx=7, fill="url(#gap)")
        canvas.box((LEFT + 14, y + 8, 170, LANE - 16), rx=7, fill="#ffffff")
        canvas.text((LEFT + 28, y + 30), lane.gap, 20, font_weight="bold")
        return
    cells(canvas, lane, way, (hours, until, y))
    week(canvas, lane, way, (days, until, y))


def heading(canvas, hours, bottom):
    canvas.text((30, 42), "Anzahl je Stunde, letzte 24 Stunden (Berliner Zeit)", 22, fill=paint.SOFT)
    canvas.text((WEEK, 42), "7 Tage, Summe", 22, fill=paint.SOFT)
    for number, hour in enumerate(hours):
        when = datetime.fromtimestamp(hour, ZONE)
        x = LEFT + number * CELL
        canvas.text((x + CELL / 2, HEAD - 14), f"{when.hour}", 20, fill=paint.SOFT, text_anchor="middle")
        if when.hour == 0:
            canvas.line((x, HEAD - 38), (x, bottom), stroke=paint.SOFT, stroke_width=2)
            canvas.text((x + 6, HEAD - 38), f"{when:%d.%m.}", 20, fill=paint.SOFT)


def draw(peers, until, uncovered):
    """
    Args:
        peers: The counterparts.
        until: The rounded end of the picture; later moments wait for the next one.
        uncovered: The lines that say what is not counted.

    Returns:
        The finished canvas.
    """
    last = until - 1
    hours = [last // HOUR * HOUR - back * HOUR for back in range(HOURS - 1, -1, -1)]
    days = first_day(last)
    canvas = paint.Canvas(WIDTH, HEAD + len(peers) * PEER + 30 + 28 * len(uncovered))
    y = HEAD
    for number, peer in enumerate(peers):
        if number % 2 == 0:
            canvas.box((16, y - 2, WIDTH - 32, PEER - 6), rx=12, fill="#e9edf1")
        canvas.text((30, y + 36), peer.name, 24, font_weight="bold")
        canvas.text((30, y + 66), paint.shorten(peer.note, 264, 19), 19, fill=paint.SOFT)
        for place, (way, lane) in enumerate((("in", peer.received), ("out", peer.sent))):
            stripe(canvas, lane, way, (hours, days, until, y + 5 + place * LANE))
        y += PEER
    heading(canvas, hours, y - 16)
    for number, words in enumerate(uncovered):
        canvas.text((30, y + 26 + 28 * number), words, 20, fill=paint.SOFT)
    return canvas
