from __future__ import annotations

import contextlib
import datetime
import os
import shutil
from collections.abc import Callable, Iterable
from pathlib import Path

from . import second, withdrawn
from .box import Box, pack_owners
from .config import Config, note, read_state
from .repo import (
    DAMAGED,
    FRESH,
    GOOD,
    NIGHT,
    OWNERS,
    SAFETY,
    Copy,
    Repo,
    changed,
    mend,
    stored,
)
from .run import Failure

RESERVE = ".reserve"
RESERVE_BYTES = 256 << 20
FLOOR = 2 << 30
EXTRA_DAYS = 14
TONIGHT = datetime.timedelta(hours=20)
GIB = 1 << 30
PERIODS = (
    lambda copy: copy.time.date(),
    lambda copy: tuple(copy.time.isocalendar())[:2],
    lambda copy: (copy.time.year, copy.time.month),
)


def newest_per(copies: Iterable[Copy], period: Callable[[Copy], object], count: int) -> set[str]:
    """Args:
        copies: good copies.
        period: gives the day, week or month of a copy.
        count: how many periods to keep.

    Returns:
        The ids of the newest copy of each of the newest periods.
    """
    latest: dict[object, str] = {}
    for copy in sorted(copies, key=lambda copy: copy.time, reverse=True):
        latest.setdefault(period(copy), copy.id)
    return set(list(latest.values())[: max(count, 0)])


def counted(good: list[Copy], keep: tuple[int, int, int]) -> set[str]:
    """Args:
        good: the good copies, at least one.
        keep: how many daily, weekly and monthly copies stay.

    Returns:
        The ids of the copies that stay. The newest good copy is always one of them.
    """
    nights = [copy for copy in good if copy.kind == NIGHT]
    periods = [newest_per(nights, period, count) for period, count in zip(PERIODS, keep, strict=True)]
    return {max(good, key=lambda copy: copy.time).id}.union(*periods)


def outlived(copy: Copy, line: datetime.datetime) -> bool:
    return (copy.good and copy.kind == NIGHT) or copy.time <= line


def expired(copies: list[Copy], keep: tuple[int, int, int], now: datetime.datetime) -> list[Copy]:
    """Args:
        copies: every copy of one place.
        keep: how many daily, weekly and monthly copies stay.
        now: the present moment.

    Returns:
        The copies to delete, none while no copy is good. Damaged copies and those saved before a restore
        go after two weeks, but never while they are newer than the newest good copy.
    """
    good = [copy for copy in copies if copy.good]
    if not good:
        return []
    stay = counted(good, keep)
    line = min(max(copy.time for copy in good), now - datetime.timedelta(days=EXTRA_DAYS))
    return [copy for copy in copies if copy.id not in stay and outlived(copy, line)]


def need_space(folder: Path, box_bytes: int, first: bool) -> None:
    """Args:
        folder: the folder of the copies.
        box_bytes: the most the box can hold, which is all its pool holds.
        first: whether no copy exists yet, so nothing is shared.

    Raises:
        Failure: when the copy may not fit.
    """
    free = shutil.disk_usage(folder).free
    needed = box_bytes if first else max(FLOOR, box_bytes // 10)
    if free < needed:
        raise Failure(f"the data disk has {free / GIB:.1f} GiB free and the copy may need {needed / GIB:.1f} GiB")


@contextlib.contextmanager
def reserve(folder: Path):
    """Args:
        folder: the folder of the copies, where a file keeps room to clean up on a full disk.
    """
    path = folder / RESERVE
    if not path.exists():
        with contextlib.suppress(OSError), path.open("wb") as out:
            os.posix_fallocate(out.fileno(), 0, RESERVE_BYTES)
    try:
        yield
    except Failure:
        path.unlink(missing_ok=True)
        raise


def tidy(repo: Repo, finished: bool) -> None:
    """Args:
        repo: the copies on this machine.
        finished: whether the last run came to its end, so that nothing half-written lies about.
    """
    repo.restic("unlock", "--remove-all")
    unfinished = [copy.id for copy in repo.copies() if FRESH in copy.tags]
    if unfinished or not finished:
        repo.delete(unfinished)


def examine(repo: Repo, folder: Path) -> set[Path]:
    """Args:
        repo: the copies on this machine.
        folder: their folder.

    Returns:
        The files that were read back and are in order. Copies that lost a piece are marked damaged.
    """
    files = stored(folder)
    broken = changed(files)
    if broken:
        mend(repo, broken)
        judge(repo, [copy for copy in repo.copies() if copy.good])
        files = stored(folder)
    return files


def judge(repo: Repo, copies: list[Copy]) -> None:
    """Args:
        repo: the copies on this machine.
        copies: those whose mark may no longer be true.
    """
    for copy in copies:
        whole = repo.whole(copy.id)
        if whole and not copy.good:
            repo.mark(copy.id, GOOD, DAMAGED)
        elif copy.good and not whole:
            repo.mark(copy.id, DAMAGED, GOOD)


def make(config: Config, repo: Repo, kind: str) -> str:
    """Args:
        config: the settings.
        repo: the copies on this machine.
        kind: night or before-restore.

    Returns:
        The id of the new copy, not yet marked good.
    """
    # Exception: a copy with lost pieces would pass its unchanged files on to the next one, with the same hole.
    afresh = any(DAMAGED in copy.tags for copy in repo.copies())
    with Box(config.box, config.project).frozen() as (path, owners):
        return repo.add(str(path), (kind, FRESH, OWNERS + pack_owners(owners)), afresh)


def save(config: Config, kind: str, now: datetime.datetime) -> None:
    """Args:
        config: the settings.
        kind: night or before-restore.
        now: the present moment.

    Raises:
        Failure: when the copy could not be made or read back.
    """
    folder = Path(config.folder)
    repo = Repo(config.folder)
    own = Box(config.box, config.project)
    own.shut_out(folder)
    with reserve(folder):
        read = examine(repo, folder)
        copies = repo.copies()
        if copies and copies[-1].time > now:
            raise Failure(f"the clock of the Pi says {now:%Y-%m-%d %H:%M}, but a copy from {copies[-1].name} exists")
        need_space(folder, shutil.disk_usage(own.disk()).used, not copies)
        fresh = make(config, repo, kind)
        if changed(stored(folder) - read) or not repo.whole(fresh):
            raise Failure("the data disk gave back other bytes than were written")
        repo.mark(fresh, GOOD, FRESH)
        judge(repo, [copy for copy in repo.copies() if DAMAGED in copy.tags])
        keep = (config.keep_daily, config.keep_weekly, config.keep_monthly)
        repo.delete([copy.id for copy in expired(repo.copies(), keep, now)])


def newest(repo: Repo) -> dict[str, str]:
    """Args:
        repo: the copies on this machine.

    Returns:
        The time of the newest good copy, or nothing when the copies cannot be listed.
    """
    try:
        good = [copy for copy in repo.copies() if copy.good]
    except Failure:
        return {}
    return {"newest": good[-1].time.isoformat() if good else ""}


def fresh_enough(repo: Repo, now: datetime.datetime) -> bool:
    good = [copy for copy in repo.copies() if copy.good and copy.kind == NIGHT]
    return bool(good) and now - good[-1].time < TONIGHT


def attempt(config: Config, kind: str, again: bool) -> str:
    """Args:
        config: the settings.
        kind: night or before-restore.
        again: whether to copy even when tonight's copy is there.

    Returns:
        A sentence with the result.

    Raises:
        Failure: when no good copy came out; the reason is noted for the news.
    """
    now = datetime.datetime.now().astimezone()
    repo = Repo(config.folder)
    finished = read_state()["night"]["ok"]
    note({"night": {"at": now.isoformat(), "ok": False, "why": "the run was cut off"}})
    said = "OK: the copy is made, read back and marked good"
    try:
        stored(Path(config.folder))
        tidy(repo, finished)
        if again or not fresh_enough(repo, now):
            save(config, kind, now)
        else:
            said = "OK: tonight's copy is there already"
    except Failure as error:
        note({"night": {"at": now.isoformat(), "ok": False, "why": error.short}, **newest(repo)})
        with contextlib.suppress(Failure):
            tidy(repo, finished=False)
        raise
    note({"night": {"at": now.isoformat(), "ok": True, "why": ""}, **newest(repo)})
    return said


def night(config: Config, again: bool) -> str:
    """Args:
        config: the settings.
        again: whether to copy even when tonight's copy is there.

    Returns:
        A sentence with the result.

    Raises:
        Failure: when one of the two places did not get its copy.
    """
    withdrawn.collect(config)
    said = attempt(config, NIGHT, again)
    try:
        second.send(config)
    except Failure as error:
        raise Failure(f"{said}, but it did not reach the second place: {error}") from error
    return said


__all__ = ["RESERVE", "SAFETY", "attempt", "expired", "need_space", "night"]
