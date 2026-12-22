from __future__ import annotations

import shutil
from pathlib import Path

from . import withdrawn
from .box import PLAIN, Box
from .config import Config, note, read_state
from .night import attempt
from .repo import SAFETY, Copy, Repo
from .run import Failure, call
from .trial import examine, pick, second_box, table, wake

BEFORE = "walle-before-restore"
CLEAN = "clean"
OWNER = "volatile.last_state.idmap"
START = "boot.autostart"
FRESH = "rootfs.new"
OLD = "rootfs.old"
MARK = "user.walle-backup.restore"
RUNNING = "running"
PATIENCE = 120


def plan(config: Config, day: str) -> str:
    """Args:
        config: the settings.
        day: the day of a copy, or its day and time.

    Returns:
        What a restore would replace, one fact per line.
    """
    copies = Repo(config.folder).copies()
    copy = pick(copies, day)
    people = len(withdrawn.known(withdrawn.KEPT, Path(config.folder) / withdrawn.NAME))
    listed = read_state().get("deletions", {}).get("why", "it was never read")
    return "\n".join(
        [
            f"date: {copy.day}",
            f"copy: {copy.name}",
            f"replaced: everything in {config.box}: chats, databases, memory, skills, settings and programs",
            f"lost: what {config.box} learned after {copy.name}",
            "saved first: the present state, as one more copy; make backup-list shows it",
            f"deletions: {people} people took back their consent and stay deleted",
            *([f"warning: the newest list of deletions could not be read: {listed}"] if listed else []),
        ]
    )


def prepare(config: Config, second: Box) -> str:
    """Args:
        config: the settings.
        second: the second box, filled from the copy.

    Returns:
        The table of the checks. The box is stopped and its snapshot holds the state to bring back.

    Raises:
        Failure: when a check fails, so nothing is replaced.
    """
    wake(second)
    gone = withdrawn.apply(config, second)
    second.incus("snapshot", "create", second.name, CLEAN)
    lines = examine(config, second)
    wrong = [found for _, passed, found in lines if not passed]
    if wrong:
        raise Failure(f"{table(lines)}\nthe copy did not pass, so nothing was replaced: {'; '.join(wrong)}")
    second.incus("stop", second.name, "--force")
    return f"{table(lines)}\nPeople on the list of deletions, {gone}"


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
    before = own.query()["config"].get(MARK, "")
    saved = BEFORE in own.snapshots()
    if before and saved:
        halt(own)
        own.incus("snapshot", "restore", own.name, BEFORE)
    if before == RUNNING and not own.running():
        own.incus("start", own.name)
    if before:
        own.incus("config", "unset", own.name, MARK)
    own.drop_snapshot(BEFORE)
    return bool(before)


def replace(config: Config, second: Box) -> None:
    """Args:
        config: the settings.
        second: the second box, stopped, with the snapshot of the state to bring back.

    Raises:
        Failure: when a step failed; the state before is back then.
    """
    own = Box(config.box, config.project)
    owners = second.query()["config"].get(OWNER, PLAIN)
    own.incus("config", "set", own.name, f"{MARK}={RUNNING if own.running() else 'stopped'}")
    try:
        halt(own)
        attempt(config, SAFETY)
        own.incus("snapshot", "create", own.name, BEFORE)
        started = own.query()["config"].get(START, "")
        own.incus("config", "set", own.name, f"{START}=false")
        swap(own, second.saved(CLEAN), owners)
        own.incus("start", own.name)
        own.run("true")
        own.incus("config", "set", own.name, f"{START}={started}", f"{MARK}=")
    except (Failure, OSError) as error:
        undo(config)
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
    copy: Copy = pick(Repo(config.folder).copies(), day)
    if typed != copy.day:
        raise Failure(f"the date {typed} is not {copy.day}, so nothing was replaced")
    undo(config)
    warning = withdrawn.collect(config)
    with second_box(config, copy) as second:
        checked = prepare(config, second)
        replace(config, second)
    note({"cut": ""})
    said = f"\nWARNING: the newest list of deletions could not be read: {warning}" if warning else ""
    return f"{checked}{said}\nOK: {config.box} is back as he was at {copy.name}"
