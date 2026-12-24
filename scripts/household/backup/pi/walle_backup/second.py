from __future__ import annotations

import contextlib
import datetime
import shlex
import time
from pathlib import Path

from . import withdrawn
from .config import HOME, Config, note, read_state
from .repo import LIST, Copy, Repo
from .run import Failure, call, named

NONE = "none"
NEWEST = "newest"
SHORT = 60
LONG = 10 * 3600
HOURLY = 3 * 3600
STAY = 7
CHOICES = (
    "BatchMode=yes",
    "IdentitiesOnly=yes",
    "StrictHostKeyChecking=yes",
    "ConnectTimeout=20",
    "ServerAliveInterval=30",
)


class Place:
    def __init__(self, config: Config, seconds: float):
        if config.second == NONE:
            raise Failure("no second place is set; fill in BACKUP_SECOND and run make backup-install")
        choices = [*CHOICES, f"UserKnownHostsFile={HOME / 'known_hosts'}", f"Port={config.second_port}"]
        login = [part for choice in choices for part in ("-o", choice)]
        self.command = ["ssh", "-i", str(HOME / "second_key"), *login, config.second]
        self.end = time.monotonic() + seconds

    def damaged(self, month: str) -> list[str]:
        return call([*self.command, "check", month], timeout=max(1, self.end - time.monotonic())).split()

    def months(self) -> list[str]:
        return call([*self.command, "months"], timeout=SHORT).split()

    def room(self) -> None:
        call([*self.command, "room"], timeout=SHORT)

    def answers(self) -> bool:
        with contextlib.suppress(Failure):
            return time.monotonic() < self.end and bool(self.months())
        return False

    def repo(self, month: str) -> Repo:
        program = shlex.join([*self.command, "month", month])
        return Repo("rclone:", "-o", f"rclone.program={program}", end=self.end)


def chosen(copies: list[Copy], month: str) -> list[str]:
    """Args:
        copies: the copies on the Pi, oldest first.
        month: the month that is being filled, such as 2026-12.

    Returns:
        The good copies of that month, or the newest good one when it has none.
    """
    good = [copy for copy in copies if copy.good]
    return [copy.id for copy in good if copy.time.strftime("%Y-%m") == month] or [copy.id for copy in good[-1:]]


def deliver(config: Config, seconds: float) -> dict:
    """Args:
        config: the settings.
        seconds: how long all of it may take.

    Returns:
        The time of the newest copy in the second place and whether all its bytes are in order.

    Raises:
        Failure: when the second place cannot be reached or refuses.
    """
    place = Place(config, seconds)
    place.room()
    month = datetime.datetime.now().strftime("%Y-%m")
    repo = place.repo(month)
    origin = ("--from-repo", config.folder, "--from-password-file", str(repo.key))
    if month not in place.months():
        repo.restic("init", *origin, "--copy-chunker-params")
    ids = chosen(Repo(config.folder).copies(), month)
    if ids:
        repo.restic("copy", *origin, *ids)
    entries = withdrawn.known(withdrawn.KEPT)
    if entries and read_list(repo) != entries:
        repo.restic("backup", "--tag", LIST, str(withdrawn.KEPT))
    there = [copy.time for copy in repo.copies() if copy.good]
    return {"newest": max(there).isoformat() if there else "", "damaged": place.damaged(month)}


def read_list(repo: Repo) -> dict[str, str]:
    """Args:
        repo: one month of the second place.

    Returns:
        The deletion list saved there, empty when there is none.
    """
    if '"id"' not in repo.restic("snapshots", "--no-lock", "--json", "--tag", LIST):
        return {}
    return withdrawn.parse(repo.restic("dump", "--no-lock", "--tag", LIST, "latest", str(withdrawn.KEPT)))


def send(config: Config, seconds: float) -> None:
    """Args:
        config: the settings.
        seconds: how long all of it may take.

    Raises:
        Failure: when the second place cannot be reached or refuses; the reason is noted for the news.
    """
    if config.second == NONE:
        return
    now = datetime.datetime.now().astimezone().isoformat()
    before = read_state()["second"]
    try:
        with named():
            result = deliver(config, seconds)
    except Failure as error:
        note({"second": {**before, "why": error.short}})
        raise
    note({"second": {**result, "reached": now, "why": ""}, "unsent": False})


def broken(place: Place, month: str) -> bool:
    """Args:
        place: the second place.
        month: a month it holds.

    Returns:
        Whether files of that month are missing or hold other bytes than before. The server reads every byte itself.
        A line that drops for a moment is no reason, so it is asked twice.

    Raises:
        Failure: when the second place stops answering.
    """
    for _ in range(2):
        try:
            place.repo(month).restic("check", "--no-lock")
            return bool(place.damaged(month))
        except Failure:
            if not place.answers():
                raise
    return True


def vanished(seen: list[str], there: list[str]) -> list[str]:
    """Args:
        seen: the months the second place held before.
        there: those it holds now.

    Returns:
        The months it lost. It deletes a month itself only when seven newer ones are there.
    """
    return [month for month in seen if month not in there and sum(other > month for other in there) < STAY]


def survey(config: Config) -> None:
    """Args:
        config: the settings. The months that are gone from the second place, or whose copies lack a file there or
            hold a changed one, are noted for the news.

    Raises:
        Failure: when the second place stops answering, which says nothing about its files. That is noted too.
    """
    if config.second == NONE:
        return
    before = read_state()
    try:
        place = Place(config, HOURLY)
        there = place.months()
        gone = vanished(before["months"], there)
        lost = gone + [month for month in there if broken(place, month)]
    except Failure:
        note({"unsearched": before["unsearched"] or datetime.datetime.now().astimezone().isoformat()})
        raise
    note({"lost": sorted(lost), "months": sorted({*there, *gone}), "unsearched": ""})


def gather(place: Place, months: list[str], folder: Path) -> list[str]:
    """Args:
        place: the second place.
        months: the months it holds.
        folder: the folder of the copies.

    Returns:
        The months whose list of deletions could not be read. The Pi knows every line of the others now.
    """
    unread = []
    for month in months:
        try:
            withdrawn.keep(read_list(place.repo(month)), folder)
        except Failure:
            unread.append(month)
    return unread


def fetch(config: Config, month: str) -> str:
    """Args:
        config: the settings.
        month: the month to bring back, or newest for the newest one that holds a good copy.

    Returns:
        A sentence with the result.

    Raises:
        Failure: when the second place holds no good copy of that month.
    """
    place = Place(config, LONG)
    months = sorted(place.months(), reverse=True)
    before = withdrawn.entries_of(config).keys()
    unread = gather(place, months, Path(config.folder))
    for name in months if month == NEWEST else [name for name in months if name == month]:
        far = place.repo(name)
        ids = [copy.id for copy in far.copies() if copy.good]
        if ids:
            origin = ("--from-repo", far.address, "--from-password-file", str(far.key))
            Repo(config.folder, *far.options, end=place.end).restic("copy", "--no-lock", *origin, *ids)
            people = withdrawn.known(withdrawn.KEPT).keys()
            listed = f"the list of deletions names {len(people)} people, {len(people - before)} came from there"
            warning = f"\nWARNING: the list of deletions of {' '.join(unread)} could not be read" if unread else ""
            return f"OK: {len(ids)} copies of {name} are here now; {listed}{warning}"
    raise Failure(f"the second place holds no good copy of {month}; the months there: {' '.join(months)}")
