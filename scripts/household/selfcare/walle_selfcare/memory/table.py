from pathlib import Path
from typing import NamedTuple

FILE = Path(__file__).with_name("table.tsv")
SYSTEM, BOX, GROUP, SERVICE = "system", "box", "group", "service"
ALWAYS = "always"
YES = "yes"
WALLE, HOME, SECOND = "walle", "home", "walle-second"
INSIDE = {"box": WALLE, "home": HOME}
NOTHING = "-"


class Row(NamedTuple):
    kind: str
    program: str
    place: str
    importance: str
    limit_mib: int
    value: str
    ends: str
    unit: str
    without: str
    guard: str


def rows():
    """Returns:
        Every line of the table, in its order.
    """
    lines = FILE.read_text(encoding="utf-8").splitlines()
    cells = [line.split("\t") for line in lines[1:]]
    return [Row(*line[:4], int(line[4]), *line[5:]) for line in cells]


def limit(kind, program, place):
    """Args:
        kind: system, box, group or service.
        program: its name.
        place: pi, box or home.

    Returns:
        The MiB it may take.
    """
    found = [row.limit_mib for row in rows() if row[:3] == (kind, program, place)]
    return found[0]


def important():
    """Returns:
        Lines of the Pi itself, both boxes that always run and every program of the Pi that is
        marked "always". Programs in a box are part of the limit of that box.
    """
    return [row for row in rows() if (row.place, row.importance) == ("pi", ALWAYS)]
