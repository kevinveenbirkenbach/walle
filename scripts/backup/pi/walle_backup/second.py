from __future__ import annotations

import datetime
import shlex
from pathlib import Path

from . import withdrawn
from .config import HOME, Config, note, read_state
from .repo import LIST, Copy, Repo
from .run import Failure, call

NONE = "none"
SHORT = 60
LONG = 6 * 3600


class Place:
    def __init__(self, config: Config, home: Path = HOME):
        if config.second == NONE:
            raise Failure("no second place is set; fill in BACKUP_SECOND and run make backup-install")
        self.command = [
            "ssh", "-i", str(home / "second_key"), "-p", str(config.second_port),
            "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", f"UserKnownHostsFile={home / 'known_hosts'}", "-o", "ConnectTimeout=20",
            "-o", "ServerAliveInterval=30", config.second,
        ]  # fmt: skip

    def ask(self, *words: str, timeout: float = SHORT) -> str:
        return call([*self.command, *words], timeout=timeout)

    def months(self) -> list[str]:
        return self.ask("months").split()

    def repo(self, month: str) -> Repo:
        program = shlex.join([*self.command, "month", month])
        return Repo("rclone:", ("-o", f"rclone.program={program}"))


def chosen(copies: list[Copy], month: str) -> list[str]:
    """Args:
        copies: the copies on the Pi, oldest first.
        month: the month that is being filled, such as 2026-12.

    Returns:
        The good copies of that month, or the newest good one when it has none.
    """
    good = [copy for copy in copies if copy.good]
    return [copy.id for copy in good if copy.time.strftime("%Y-%m") == month] or [copy.id for copy in good[-1:]]


def deliver(config: Config) -> dict:
    """Args:
        config: the settings.

    Returns:
        The time of the newest copy in the second place and whether all its bytes are in order.

    Raises:
        Failure: when the second place cannot be reached or refuses.
    """
    place = Place(config)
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
    damaged = place.ask("check", month, timeout=LONG).split()
    return {"newest": max(there).isoformat() if there else "", "damaged": damaged}


def read_list(repo: Repo) -> dict[str, str]:
    """Args:
        repo: one month of the second place.

    Returns:
        The deletion list saved there, empty when there is none.
    """
    if '"id"' not in repo.restic("snapshots", "--no-lock", "--json", "--tag", LIST):
        return {}
    return withdrawn.parse(repo.restic("dump", "--tag", LIST, "latest", str(withdrawn.KEPT)))


def send(config: Config) -> None:
    """Args:
        config: the settings.

    Raises:
        Failure: when the second place cannot be reached or refuses; the reason is noted for the news.
    """
    if config.second == NONE:
        return
    now = datetime.datetime.now().astimezone().isoformat()
    before = read_state().get("second", {})
    try:
        result = deliver(config)
    except Failure as error:
        note({"second": {**before, "why": error.short}})
        raise
    note({"second": {**result, "reached": now, "why": ""}})


def fetch(config: Config, month: str) -> str:
    """Args:
        config: the settings.
        month: the month to bring back, or newest.

    Returns:
        A sentence with the result.

    Raises:
        Failure: when the second place holds no such month.
    """
    place = Place(config)
    months = place.months()
    if month == "newest" and months:
        month = max(months)
    if month not in months:
        raise Failure(f"the second place holds no month {month}; it holds: {' '.join(months) or 'nothing'}")
    far = place.repo(month)
    ids = [copy.id for copy in far.copies() if copy.good]
    if ids:
        origin = ("--from-repo", far.address, "--from-password-file", str(far.key))
        Repo(config.folder, far.options).restic("copy", *origin, *ids)
    withdrawn.keep(read_list(far), Path(config.folder))
    return f"OK: {len(ids)} copies of {month} are on the data disk now"
