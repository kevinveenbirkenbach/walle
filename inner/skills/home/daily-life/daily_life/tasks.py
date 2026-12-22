from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from . import DailyError, ical
from .words import Item, understand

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
    open: bool


def title(todo):
    text = todo["SUMMARY"].text.strip()
    try:
        return understand(text)
    except DailyError:
        return Item(Decimal(1), "", text)


def read(entry):
    """
    Args:
        entry: Entry of the cloud.

    Returns:
        The Task in it, or None when it is private, empty or no task.
    """
    todos = ical.components(entry.data, KIND)
    if not todos or "SUMMARY" not in todos[0] or not todos[0]["SUMMARY"].text.strip():
        return None
    todo = todos[0]
    if not ical.public(todo):
        return None
    closed = "COMPLETED" in todo or ("STATUS" in todo and todo["STATUS"].value.upper() in CLOSED)
    mark = todo[MARK].value if MARK in todo else ""
    return Task(entry.href, entry.etag, entry.data, title(todo), mark, not closed)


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
