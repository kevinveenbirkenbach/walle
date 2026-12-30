from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import paint

ZONE = ZoneInfo("Europe/Berlin")
HOUR = 3600
DONE, RUNNING, FORECAST = "done", "running", "forecast"
WAITING, OPEN, PLANNED, UNREADABLE = "waiting", "open", "planned", "unreadable"
WIDTH, LABELS, STATUS = 1764, 500, 450
LEFT, RIGHT = 30 + LABELS, WIDTH - STATUS
ROW, HEAD, SIZE, CLUSTER, SHORTEST = 50, 142, 22, 60, 10
COLOURS = {
    DONE: "#2f7d32", RUNNING: "#1d4ed8", FORECAST: "#1d4ed8", WAITING: "#c2410c", OPEN: "#52606d",
    PLANNED: "#4c51bf", UNREADABLE: "#b42318",
}
LEGEND = (
    (DONE, "fertig"), (RUNNING, "in Arbeit oder beauftragt"),
    (FORECAST, "Schätzung von–bis"), (WAITING, "wartet auf dich"),
    (OPEN, "offen, Zeit unbekannt"), (PLANNED, "fester Termin"),
)


@dataclass(frozen=True)
class Row:
    """
    Args:
        label: What it is about.
        state: One of the states above.
        text: The state and the times in words.
        since: Since when it runs, or None.
        span: The earliest and the latest end, or None.
        marks: Single moments, as finished jobs or the next run.
    """

    label: str
    state: str
    text: str
    since: float | None = None
    span: tuple | None = None
    marks: tuple = ()


@dataclass(frozen=True)
class Scale:
    """
    Args:
        now: The rounded present.
        start: The left edge.
        end: The right edge.
    """

    now: float
    start: float
    end: float

    def x(self, moment):
        inside = min(max(moment, self.start), self.end)
        return LEFT + (inside - self.start) / (self.end - self.start) * (RIGHT - LEFT - 30)

    def holds(self, moment):
        return self.start <= moment <= self.end


def clock(moment, now):
    """
    Args:
        moment: A time in seconds.
        now: The present in seconds.

    Returns:
        The time in Berlin, with the day when it is not today.
    """
    when, today = (datetime.fromtimestamp(each, ZONE) for each in (moment, now))
    days = {today.date(): "", today.date() + timedelta(days=1): "morgen ", today.date() - timedelta(days=1): "gestern "}
    day = days[when.date()] if when.date() in days else f"{when:%d.%m.} "
    return f"{day}{when:%H:%M}"


def symbol(canvas, state, at):
    x, y = at
    colour = COLOURS[state]
    if state == DONE:
        canvas.add("circle", cx=x, cy=y, r=11, fill=colour)
        canvas.add("path", d=f"M{x - 5:.1f} {y:.1f}l4 4 7-8", fill="none", stroke="#ffffff", stroke_width=3)
    elif state == RUNNING:
        canvas.add("path", d=f"M{x - 8:.1f} {y - 10:.1f}l18 10-18 10z", fill=colour)
    elif state == FORECAST:
        canvas.box((x - 14, y - 9, 28, 18), fill="url(#hatch)", stroke=colour, stroke_width=2)
    elif state == WAITING:
        canvas.add("path", d=f"M{x:.1f} {y - 13:.1f}l13 13-13 13-13-13z", fill=colour)
        canvas.text((x, y + 6), "!", 16, fill="#ffffff", text_anchor="middle", font_weight="bold")
    elif state == PLANNED:
        canvas.box((x - 8, y - 8, 16, 16), fill="#ffffff", stroke=colour, stroke_width=3)
    else:
        canvas.add("circle", cx=x, cy=y, r=11, fill="#ffffff", stroke=colour, stroke_width=2, stroke_dasharray="4 3")
        canvas.text((x, y + 6), "?", 16, fill=colour, text_anchor="middle", font_weight="bold")


def clusters(places):
    """
    Args:
        places: The positions of the marks of one row, from left to right.

    Returns:
        The same positions in groups; marks that would cover each other share one group.
    """
    found = []
    for place in places:
        if found and place - found[-1][0] < CLUSTER:
            found[-1].append(place)
        else:
            found.append([place])
    return found


def moments(canvas, row, scale, y):
    for places in clusters([scale.x(mark) for mark in row.marks if scale.holds(mark)]):
        symbol(canvas, row.state, (places[-1], y))
        if len(places) > 1:
            look = {"fill": COLOURS[row.state], "text_anchor": "end", "font_weight": "bold"}
            canvas.text((places[-1] - 16, y + 7), f"{len(places)}×", 20, **look)


def track(canvas, row, scale, y):
    colour = COLOURS[row.state]
    if row.since is not None:
        begin = scale.x(row.since)
        if scale.x(scale.now) - begin >= SHORTEST:
            canvas.box((begin, y - 5, scale.x(scale.now) - begin, 10), fill=COLOURS[RUNNING])
    if row.span:
        begin, end = (scale.x(each) for each in row.span)
        look = {"fill": "url(#hatch)", "stroke": COLOURS[FORECAST], "stroke_width": 2, "rx": 4}
        canvas.box((begin, y - 12, max(end - begin, 8), 24), **look)
    if row.state in (OPEN, WAITING) and not row.span:
        begin = scale.x(scale.now) + 16
        canvas.line((begin, y), (RIGHT - 30, y), stroke=colour, stroke_width=3, stroke_dasharray="3 9")
    moments(canvas, row, scale, y)


def axis(canvas, scale):
    bottom = canvas.height - 24
    hour = -(-scale.start // HOUR) * HOUR
    while hour <= scale.end:
        when = datetime.fromtimestamp(hour, ZONE)
        if when.hour % 3 == 0:
            x = scale.x(hour)
            midnight = when.hour == 0
            look = {"stroke": paint.SOFT, "stroke_width": 2} if midnight else {"stroke": paint.FAINT, "stroke_width": 1}
            canvas.line((x, HEAD - 14), (x, bottom), **look)
            canvas.text((x, HEAD - 24), f"{when.hour}", 20, fill=paint.SOFT, text_anchor="middle")
            if midnight:
                canvas.text((x, HEAD - 48), f"{when:%d.%m.}", 20, fill=paint.SOFT, text_anchor="middle")
        hour += HOUR


def present(canvas, scale):
    x = scale.x(scale.now)
    canvas.line((x, HEAD - 14), (x, canvas.height - 24), stroke="#b42318", stroke_width=3)
    words = f"jetzt {datetime.fromtimestamp(scale.now, ZONE):%H:%M}"
    canvas.box((x - 66, HEAD - 72, 132, 30), fill="#b42318", rx=6)
    canvas.text((x, HEAD - 50), words, 20, fill="#ffffff", text_anchor="middle", font_weight="bold")


def legend(canvas):
    x = 44
    for state, words in LEGEND:
        symbol(canvas, state, (x, 34))
        canvas.text((x + 24, 41), words, 20, fill=paint.SOFT)
        x += 62 + len(words) * 11


def draw(groups, scale):
    """
    Args:
        groups: Pairs of a heading and its rows.
        scale: The present and the two edges.

    Returns:
        The finished canvas.
    """
    lines = sum(1 + len(rows) for _, rows in groups)
    canvas = paint.Canvas(WIDTH, HEAD + lines * ROW + 24)
    legend(canvas)
    axis(canvas, scale)
    present(canvas, scale)
    y = HEAD + ROW // 2
    for heading, rows in groups:
        canvas.box((16, y - 21, WIDTH - 32, 42), fill="#e4e7eb", rx=8)
        canvas.text((30, y + 8), heading, 24, font_weight="bold")
        y += ROW
        for row in rows:
            canvas.text((30, y + 8), paint.shorten(row.label, LABELS - 10, SIZE), SIZE)
            track(canvas, row, scale, y)
            symbol(canvas, row.state, (RIGHT + 14, y))
            canvas.text((RIGHT + 40, y + 8), paint.shorten(row.text, STATUS - 50, SIZE), SIZE, fill=COLOURS[row.state])
            y += ROW
    stand = f"Berliner Zeit, Stand {datetime.fromtimestamp(scale.now, ZONE):%d.%m. %H:%M}"
    canvas.text((30, HEAD - 24), stand, 20, fill=paint.SOFT)
    return canvas
