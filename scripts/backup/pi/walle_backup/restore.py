from __future__ import annotations

import shutil
from pathlib import Path

from . import withdrawn
from .box import OWNER, QUICK, Box
from .config import Config, note
from .night import attempt
from .repo import SAFETY, Copy, Repo
from .run import Failure, call, named
from .trial import examine, judge, pick, second_box, wake

BEFORE = "walle-before-restore"
CLEAN = "clean"
START = "boot.autostart"
FRESH = "rootfs.new"
OLD = "rootfs.old"
MARK = "user.walle-backup.restore"
HALTED = "halted"
REPLACING = "replacing"
RUNNING = "running"
STOPPED = "stopped"
PATIENCE = 120


def plan(config: Config, day: str) -> str:
    """Args:
        config: the settings.
        day: the day of a copy, or its day and time.

    Returns:
        What a restore would replace, one fact per line.
    """
    copy = pick(Repo(config.folder).copies(), day)
    listed = withdrawn.collect(config)
    attached = Box(config.box, config.project).attached()
    people = len(withdrawn.known(withdrawn.KEPT, Path(config.folder) / withdrawn.NAME))
    return "\n".join(
        [
            f"date: {copy.day}",
            f"copy: {copy.name}",
            f"replaced: everything in {config.box}: chats, databases, memory, skills, settings and programs",
            f"lost: what {config.box} learned after {copy.name}",
            "saved first: the present state, as one more copy; make backup-list shows it",
            f"deletions: {people} people took back their consent and stay deleted",
            *([f"not replaced: {' '.join(attached)}, because no copy holds an attached disk"] if attached else []),
            *([f"warning: the newest list of deletions could not be read: {listed}"] if listed else []),
        ]
    )


def rehearse(config: Config, copy: Copy, second: Box) -> str:
    """Args:
        config: the settings.
        copy: the copy to bring back.
        second: the second box, filled from it.

    Returns:
        How many people had to be deleted again. The box is stopped, its snapshot holds the state to bring back.

    Raises:
        Failure: when a check fails, so nothing is replaced.
    """
    wake(second)
    gone = withdrawn.apply(config, second)
    second.incus("snapshot", "create", second.name, CLEAN)
    judge(copy, examine(config, second))
    second.incus("stop", second.name, "--force")
    return f"People on the list of deletions, {gone}"


def swap(own: Box, source: Path, owners: str) -> None:
    """Args:
        own: walle's box, stopped.
        source: the root folder to bring back, on the same storage pool.
        owners: the owner map of its files.
    """
    root = own.root()
    fresh, old = root.with_name(FRESH), root.with_name(OLD)
    call(["cp", "-a", "--reflink=always", str(source), str(fresh)])
    root.rename(old)
    fresh.rename(root)
    own.incus("config", "set", own.name, f"{OWNER}={owners}")
    shutil.rmtree(old)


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
        Whether a restore had been cut off or had failed, so that the state before it is back.
    """
    own = Box(config.box, config.project)
    mark = own.setting(MARK)
    if mark.startswith(REPLACING):
        halt(own)
        own.incus("snapshot", "restore", own.name, BEFORE)
    if mark.endswith(RUNNING) and not own.running():
        own.incus("start", own.name)
    if mark:
        own.incus("config", "unset", own.name, MARK)
    own.drop_snapshot(BEFORE)
    return bool(mark)


def replace(config: Config, second: Box) -> None:
    """Args:
        config: the settings.
        second: the second box, stopped, with the snapshot of the state to bring back.

    Raises:
        Failure: when a step failed. It says whether the state before is back.
    """
    own = Box(config.box, config.project)
    owners = second.owners()
    before = RUNNING if own.running() else STOPPED
    own.incus("config", "set", own.name, f"{MARK}={HALTED} {before}")
    try:
        halt(own)
        attempt(config, SAFETY, again=True)
        own.incus("snapshot", "create", own.name, BEFORE)
        started = own.setting(START)
        own.incus("config", "set", own.name, f"{START}=false", f"{MARK}={REPLACING} {before}")
        swap(own, second.saved(CLEAN), owners)
        own.incus("start", own.name)
        own.run("true", timeout=QUICK)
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


def restore(config: Config, day: str, typed: str) -> str:
    """Args:
        config: the settings.
        day: the day of a copy, or its day and time.
        typed: the date the owner typed after reading the plan.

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
        checked = rehearse(config, copy, second)
        replace(config, second)
    note({"cut": ""})
    said = f"\nWARNING: the newest list of deletions could not be read: {warning}" if warning else ""
    return f"{checked}{said}\nOK: {config.box} is back as he was at {copy.name}"
