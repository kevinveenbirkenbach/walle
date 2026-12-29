from __future__ import annotations

import datetime
import os
from pathlib import Path

from . import withdrawn
from .box import OWNER, QUICK, Box
from .config import Config, note, read_state
from .night import attempt
from .repo import SAFETY, Copy, Repo
from .run import Failure, call, clean, named
from .trial import examine, judge, pick, second_box, wake

BEFORE = "walle-before-restore"
CLEAN = "clean"
START = "boot.autostart"
MARK = "user.walle-backup.restore"
HALTED = "halted"
REPLACING = "replacing"
RUNNING = "running"
STOPPED = "stopped"
PATIENCE = 120
STAMP = "%Y%m%dT%H%M%SZ"
SAVED = "the present state, as one more copy; make backup-list shows it"


def plan(config: Config, day: str, unsaved: bool) -> str:
    """Args:
        config: the settings.
        day: the day of a copy, or its day and time.
        unsaved: whether the present state goes without a copy of it.

    Returns:
        What a restore would replace, one fact per line.
    """
    copy = pick(Repo(config.folder).copies(), day)
    listed = withdrawn.collect(config)
    attached = Box(config.box, config.project).attached()
    people = withdrawn.entries_of(config)
    later = [consent for consent in people if consent > copy.time.astimezone(datetime.UTC).strftime(STAMP)]
    saved = "NOTHING, as you asked; the present state is gone for good" if unsaved else SAVED
    return "\n".join(
        [
            f"date: {copy.day}",
            f"copy: {copy.name}",
            f"replaced: everything in {config.box}: chats, databases, memory, skills, settings and programs",
            f"lost: what {config.box} learned after {copy.name}",
            f"saved first: {saved}",
            f"deletions: {len(people)} people took back their consent and stay deleted; unsure places wait for you",
            *(
                [f"warning: {len(later)} of them said yes after this copy; look yourself for older traces"]
                if later
                else []
            ),
            *([f"not replaced: {' '.join(attached)}, because no copy holds an attached disk"] if attached else []),
            *([f"warning: the newest list of deletions could not be read: {listed}"] if listed else []),
        ]
    )


def rehearse(config: Config, copy: Copy, second: Box, entries: dict[str, str], emptied: bool) -> str:
    """Args:
        config: the settings.
        copy: the copy to bring back.
        second: the second box, filled from it.
        entries: the people who must not come back.
        emptied: whether an empty folder takes the place of each folder of them that is a link and leads nowhere.

    Returns:
        How many people had to be deleted again, and what the owner has to look at afterwards. The box is stopped, its
        snapshot holds the state to bring back.

    Raises:
        Failure: when a check fails, so nothing is replaced.
    """
    wake(second)
    said = withdrawn.empty_links(config, second, entries) if emptied else ""
    gone = f"{withdrawn.apply(config, second, entries)}\n{said}".rstrip()
    second.incus("snapshot", "create", second.name, CLEAN)
    judge(copy, examine(config, second))
    second.incus("stop", second.name, "--force")
    return f"People on the list of deletions, {clean(gone)}"


def swap(own: Box, source: Path, owners: str) -> None:
    """Args:
        own: walle's box, stopped, with a snapshot of its state.
        source: the root folder to bring back, on the same storage pool.
        owners: the owner map of its files.
    """
    root = own.clear()
    os.sync()
    call(["cp", "-a", "--reflink=always", str(source), str(root)])
    os.sync()
    own.incus("config", "set", own.name, f"{OWNER}={owners}")


def halt(own: Box) -> None:
    if not own.running():
        return
    try:
        own.incus("stop", own.name, "--timeout", str(PATIENCE))
    except Failure:
        own.incus("stop", own.name, "--force")


def undo(config: Config) -> bool:
    """Args:
        config: the settings.

    Returns:
        Whether a restore had been cut off or had failed.
    """
    own = Box(config.box, config.project)
    mark = own.setting(MARK)
    if not mark and BEFORE in own.snapshots():
        mark = read_state()["replacing"]
    if mark.startswith(REPLACING):
        halt(own)
        own.incus("snapshot", "restore", own.name, BEFORE)
    if mark.endswith(RUNNING) and not own.running():
        own.incus("start", own.name)
    if mark:
        own.incus("config", "unset", own.name, MARK)
        note({"replacing": ""})
    own.drop_snapshot(BEFORE)
    return bool(mark)


def preserve(config: Config, own: Box, entries: dict[str, str]) -> None:
    """Args:
        config: the settings.
        own: walle's box, stopped.
        entries: the people the old copy was cleaned from.

    Raises:
        Failure: when somebody took back their consent since the restore began, or the state cannot be saved.
    """
    late = withdrawn.late(config, own, entries)
    if late:
        raise Failure(f"{late} people took back their consent while the copy was checked; run the restore again")
    attempt(config, SAFETY, again=True)


def replace(config: Config, second: Box, entries: dict[str, str], unsaved: bool) -> None:
    """Args:
        config: the settings.
        second: the second box, stopped, with the snapshot of the state to bring back.
        entries: the people the old copy was cleaned from.
        unsaved: whether the present state goes without a copy of it and without a look at its list of deletions.

    Raises:
        Failure: when a step failed. It says whether the state before is back.
    """
    own = Box(config.box, config.project)
    owners = second.owners()
    before = RUNNING if own.running() else STOPPED
    own.incus("config", "set", own.name, f"{MARK}={HALTED} {before}")
    try:
        halt(own)
        if not unsaved:
            preserve(config, own, entries)
        own.incus("snapshot", "create", own.name, BEFORE)
        started = own.setting(START)
        note({"replacing": f"{REPLACING} {before}"})
        own.incus("config", "set", own.name, f"{START}=false", f"{MARK}={REPLACING} {before}")
        swap(own, second.saved(CLEAN), owners)
        own.incus("start", own.name)
        own.run("true", timeout=QUICK)
        note({"replacing": ""})
        own.incus("config", "set", own.name, f"{START}={started}", f"{MARK}=")
    except (Failure, OSError) as error:
        try:
            undo(config)
        except Failure as stuck:
            raise Failure(
                f"the restore failed: {error}; the state before is not back yet, the hourly look tries again: {stuck}"
            ) from error
        raise Failure(f"the restore failed and {own.name} is back as it was before: {error}") from error
    own.drop_snapshot(BEFORE)


def restore(config: Config, day: str, typed: str, unsaved: bool, emptied: bool) -> str:
    """Args:
        config: the settings.
        day: the day of a copy, or its day and time.
        typed: the date the owner typed after reading the plan.
        unsaved: whether the present state goes without a copy of it.
        emptied: whether an empty folder takes the place of a deleted person's folder that is a link and leads nowhere.

    Returns:
        What was checked and brought back.

    Raises:
        Failure: when the typed date is another one, the copy does not pass or a step fails.
    """
    copy = pick(Repo(config.folder).copies(), day)
    if typed != copy.day:
        raise Failure(f"the date {typed} is not {copy.day}, so nothing was replaced")
    warning = withdrawn.collect(config)
    with named(), second_box(config, copy) as second:
        entries = withdrawn.entries_of(config)
        checked = rehearse(config, copy, second, entries, emptied)
        replace(config, second, entries, unsaved)
        note({"cut": ""})
    said = f"\nWARNING: the newest list of deletions could not be read: {warning}" if warning else ""
    return f"{checked}{said}\nOK: {config.box} is back as he was at {copy.name}"
