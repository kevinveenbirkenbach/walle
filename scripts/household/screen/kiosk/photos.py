from __future__ import annotations

import errno
import os
import re
from datetime import UTC, datetime
from pathlib import Path

from scripts.household.screen import files

KINDS = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
STAMP = re.compile(rb"((?:19|20)\d\d):(0[1-9]|1[0-2]):(0[1-9]|[12]\d|3[01]) [0-2]\d:[0-5]\d:[0-5]\d")
HEAD_BYTES = 131072
LIMIT = 67108864


def taken(picture: Path) -> str:
    """Args:
        picture: a picture file.

    Returns:
        The day it was taken as YYYY-MM-DD: the earliest EXIF time stamp in its head, else the day the file last changed.

    Raises:
        OSError: the file cannot be read, is no regular file or holds more bytes than a picture may.
        ValueError: the file's own time lies outside the calendar.
        OverflowError: the file's own time lies outside the calendar.
    """
    with os.fdopen(files.plain(picture), "rb") as handle:
        status = os.fstat(handle.fileno())
        if status.st_size > LIMIT:
            raise OSError(errno.EFBIG, f"holds more than {LIMIT} bytes", str(picture))
        head = handle.read(HEAD_BYTES)
        changed = status.st_mtime
    days = sorted(b"-".join(match.groups()).decode("ascii") for match in STAMP.finditer(head))
    if days:
        return days[0]
    return datetime.fromtimestamp(changed, UTC).strftime("%Y-%m-%d")


def _shown(entry: Path) -> bool:
    try:
        entry.name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return entry.suffix.lower() in KINDS and not entry.name.startswith(".")


def listing(folder: Path) -> list[dict[str, str]]:
    """Args:
        folder: the folder of the pictures.

    Returns:
        Name and day of every picture directly in it that can be read, oldest first. Links, pipes, names that are no UTF-8, files with an impossible time and files above 64 megabytes are left out.

    Raises:
        OSError: the folder cannot be read.
    """
    rows = []
    for entry in folder.iterdir():
        if _shown(entry):
            try:
                rows.append({"name": entry.name, "date": taken(entry)})
            except (OSError, ValueError, OverflowError):
                continue
    return sorted(rows, key=lambda row: (row["date"], row["name"]))
