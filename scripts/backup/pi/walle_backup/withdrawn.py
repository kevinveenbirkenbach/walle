from __future__ import annotations

import pkgutil
import re
from pathlib import Path

from .box import QUICK, Box
from .config import STATE, Config, note, write_atomic
from .run import Failure

NAME = "withdrawn.csv"
KEPT = STATE.parent / NAME
LINE = re.compile(r"^(\d{8}T\d{6}Z),(\d{4}-\d{2}-\d{2})$")
READ = 'if [ -e "$1" ] || [ -L "$1" ]; then head -c "$2" "$1"; fi'
MOST = 1 << 16
PEOPLE = 1000
MANY = 5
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
    for number, line in enumerate(text.splitlines(), 1):
        match = LINE.match(line)
        if not match:
            raise Failure(f"line {number} of the deletion list is not two dates")
        found[match[1]] = match[2]
    return found


def sift(text: str) -> tuple[dict[str, str], str]:
    """Args:
        text: the deletion list of the box.

    Returns:
        Its good lines, and what is wrong with the others, empty when all are good.
    """
    lines = text.splitlines()
    good = [line for line in lines if LINE.match(line)]
    bad = len(lines) - len(good)
    return parse("\n".join(good)), f"{bad} lines of it are not two dates" if bad else ""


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


def keep(entries: dict[str, str], folder: Path) -> None:
    """Args:
        entries: entries to add to the list on the system disk and to the one beside the copies.
        folder: the folder of the copies; it is left out while its disk is away.

    Raises:
        Failure: when the list would grow longer than any household needs.
    """
    before = known(KEPT)
    whole = {**before, **known(folder / NAME), **entries}
    if len(whole) > PEOPLE:
        raise Failure(f"the list of deletions names more than {PEOPLE} people, so nothing was added to it")
    if whole != before:
        write_atomic(KEPT, write(whole))
        note({"unsent": True})
    if folder.is_dir() and known(folder / NAME) != whole:
        write_atomic(folder / NAME, write(whole))


def hear(entries: dict[str, str], folder: Path) -> None:
    """Args:
        entries: what walle's own list says. Many new people at once are noted for the news.
        folder: the folder of the copies.
    """
    new = len(entries.keys() - known(KEPT, folder / NAME).keys())
    if new > MANY:
        note({"many": f"{new} people at once"})
    keep(entries, folder)


def collect(config: Config) -> str:
    """Args:
        config: the settings.

    Returns:
        Why walle's own list could not be read, empty when it could. The Pi then knows every good line of it.
    """
    box = Box(config.box, config.project)
    path = f"{config.agent_data}/people/{NAME}"
    try:
        if not box.running():
            return f"{config.box} is not running"
        text = box.run("sh", "-c", READ, "sh", path, str(MOST), timeout=QUICK)
        entries, why = sift(text)
        hear(entries, Path(config.folder))
    except Failure as error:
        why = error.short
    note({"deletions": {"why": why}})
    return why


def late(config: Config, own: Box, applied: dict[str, str]) -> int:
    """Args:
        config: the settings.
        own: walle's box, stopped, so that its list can no longer change.
        applied: the entries the old copy was cleaned with.

    Returns:
        How many people took back their consent since then. The Pi knows them afterwards.
    """
    hear(sift(own.read(f"{config.agent_data}/people/{NAME}", MOST))[0], Path(config.folder))
    return len(known(KEPT).keys() - applied.keys())


def entries_of(config: Config) -> dict[str, str]:
    return known(KEPT, Path(config.folder) / NAME)


def apply(config: Config, box: Box, entries: dict[str, str]) -> str:
    """Args:
        config: the settings.
        box: a running box filled from an old copy, before any service of walle starts in it.
        entries: the deletion list.

    Returns:
        How many people of the list were in the copy and are gone now.
    """
    script = pkgutil.get_data(__package__, "forget.py").decode()
    command = ("python3", "-I", "-c", script, "--data", config.agent_data, "apply", "-")
    return box.run(*command, stdin=write(entries).encode(), timeout=LONG).strip()
