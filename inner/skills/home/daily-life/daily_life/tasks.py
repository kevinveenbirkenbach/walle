from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from . import ical
from .errors import DailyError
from .words import Item, parse

KIND = "VTODO"
MARK = "X-WALLE-OP"
CLOSED = ("COMPLETED", "CANCELLED")


@dataclass(frozen=True)
class Task:
    href: str
    etag: str
    data: str
    item: Item
    mark: str


def title(todo):
    text = todo["SUMMARY"].text.strip()
    try:
        return parse(text)
    except DailyError:
        return Item(Decimal(1), "", text)


def read(entry):
    """
    Args:
        entry: Entry of the cloud.

    Returns:
        The open Task in it, or None when it is ticked off, empty or no task.
    """
    todos = ical.components(entry.data, KIND)
    if not todos or "SUMMARY" not in todos[0] or not todos[0]["SUMMARY"].text.strip():
        return None
    todo = todos[0]
    if "COMPLETED" in todo or ("STATUS" in todo and todo["STATUS"].value.upper() in CLOSED):
        return None
    mark = todo[MARK].value if MARK in todo else ""
    return Task(entry.href, entry.etag, entry.data, title(todo), mark)


def stamp():
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def rewrite(data, item, mark, uid=None):
    now = stamp()
    values = {"SUMMARY": ical.escape(str(item)), MARK: mark, "DTSTAMP": now, "LAST-MODIFIED": now}
    if uid:
        values["UID"] = uid
    return ical.change(data, KIND, values)


def fresh(item, mark, uid):
    now = stamp()
    return ical.join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//walle//daily-life//EN",
            f"BEGIN:{KIND}",
            f"UID:{uid}",
            f"DTSTAMP:{now}",
            f"CREATED:{now}",
            f"LAST-MODIFIED:{now}",
            f"SUMMARY:{ical.escape(str(item))}",
            "STATUS:NEEDS-ACTION",
            f"{MARK}:{mark}",
            f"END:{KIND}",
            "END:VCALENDAR",
        ]
    )
