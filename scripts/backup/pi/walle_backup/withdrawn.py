from __future__ import annotations

import pkgutil
import re
from pathlib import Path

from .box import Box
from .config import STATE, Config, note, write_atomic
from .run import Failure

NAME = "withdrawn.csv"
KEPT = STATE.parent / NAME
LINE = re.compile(r"^(\d{8}T\d{6}Z),(\d{4}-\d{2}-\d{2})$")
MOST = 1 << 20
LONG = 1800


def parse(text: str) -> dict[str, str]:
    """Args:
        text: a deletion list, possibly written by a broken box.

    Returns:
        The date of withdrawal per time of consent.

    Raises:
        Failure: when a line holds anything but the two dates.
    """
    found = {}
    for number, line in enumerate(text[:MOST].splitlines(), 1):
        match = LINE.match(line)
        if not match:
            raise Failure(f"line {number} of the deletion list is not two dates")
        found[match[1]] = match[2]
    return found


def write(entries: dict[str, str]) -> str:
    return "".join(f"{consent},{gone}\n" for consent, gone in sorted(entries.items()))


def known(*places: Path) -> dict[str, str]:
    """Args:
        places: files that may hold a deletion list.

    Returns:
        Every entry of every list; an entry one of them lacks is never lost.
    """
    found: dict[str, str] = {}
    for place in places:
        if place.exists():
            found.update(parse(place.read_text(encoding="utf-8")))
    return found


def keep(entries: dict[str, str], folder: Path, kept: Path = KEPT) -> bool:
    """Args:
        entries: entries to add.
        folder: the folder of the copies, which holds a second list.
        kept: the list on the system disk.

    Returns:
        Whether the list grew.
    """
    before = known(kept)
    whole = {**before, **known(folder / NAME), **entries}
    for place in (kept, folder / NAME):
        if known(place) != whole:
            write_atomic(place, write(whole))
    return whole != before


def collect(config: Config) -> str:
    """Args:
        config: the settings.

    Returns:
        Why walle's own list could not be read, empty when it could. The Pi then knows every entry of it.
    """
    box = Box(config.box, config.project)
    path = f"{config.agent_data}/people/{NAME}"
    why = ""
    try:
        if not box.running():
            return f"{config.box} is not running"
        text = box.run("sh", "-c", 'if [ -e "$1" ]; then head -c "$2" "$1"; fi', "sh", path, str(MOST))
        keep(parse(text), Path(config.folder))
    except Failure as error:
        why = error.short
    note({"deletions": {"why": why}})
    return why


def apply(config: Config, box: Box) -> str:
    """Args:
        config: the settings.
        box: a running box filled from an old copy, before any service of walle starts in it.

    Returns:
        How many people of the list were in the copy and are gone now.
    """
    script = pkgutil.get_data(__package__, "forget.py").decode()
    entries = write(known(KEPT, Path(config.folder) / NAME)).encode()
    return box.run(
        "python3", "-I", "-c", script, "--data", config.agent_data, "apply", "-", stdin=entries, timeout=LONG
    ).strip()
