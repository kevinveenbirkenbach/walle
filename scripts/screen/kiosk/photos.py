from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

KINDS = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
STAMP = re.compile(rb"((?:19|20)\d\d):(0[1-9]|1[0-2]):(0[1-9]|[12]\d|3[01]) [0-2]\d:[0-5]\d:[0-5]\d")
HEAD_BYTES = 131072


def taken(picture: Path) -> str:
    """Args:
        picture: a picture file.

    Returns:
        The day it was taken as YYYY-MM-DD: the earliest EXIF time stamp in its head, else the day the file last changed.

    Raises:
        OSError: the file cannot be read.
    """
    with picture.open("rb") as handle:
        head = handle.read(HEAD_BYTES)
    days = sorted(b"-".join(match.groups()).decode("ascii") for match in STAMP.finditer(head))
    if days:
        return days[0]
    return datetime.fromtimestamp(picture.stat().st_mtime, UTC).strftime("%Y-%m-%d")


def listing(folder: Path) -> list[dict[str, str]]:
    """Args:
        folder: the folder of the pictures.

    Returns:
        Name and day of every picture directly in it, oldest first.

    Raises:
        OSError: the folder or a picture cannot be read.
    """
    pictures = [entry for entry in folder.iterdir() if entry.is_file() and entry.suffix.lower() in KINDS and not entry.name.startswith(".")]
    rows = [{"name": picture.name, "date": taken(picture)} for picture in pictures]
    return sorted(rows, key=lambda row: (row["date"], row["name"]))
