from __future__ import annotations

import contextlib
import datetime
import json
import pkgutil
import shutil
import time
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

from . import withdrawn
from .box import OWNER, QUICK, Box, unpack_owners
from .config import Config, note, read_state
from .repo import NIGHT, Copy, Repo
from .run import Failure, call, clean, named
from .second import NEWEST

NAME = "walle-second"
MEMORY = 1 << 30
SPARE = 512 << 20
BASE = "basic.target"
ASLEEP = " ".join(f"systemd.mask={unit}" for unit in ("timers.target", "paths.target"))
INIT = f"/sbin/init systemd.unit={BASE} {ASLEEP}"
CHECKS = ("Database", "Chats", "Memory", "Skills", "Settings")
LONGEST = 240
FEW = 20
PROCESSES = 4000
WAKING = 120
WALLS = {
    "features.images": "true",
    "features.profiles": "true",
    "restricted": "true",
    "restricted.snapshots": "allow",
    "restricted.devices.nic": "block",
    "restricted.containers.nesting": "allow",
    "restricted.containers.lowlevel": "allow",
    "restricted.containers.interception": "allow",
}
KEYS = ("security.nesting", "security.syscalls.intercept.mknod", "security.syscalls.intercept.setxattr")
CHECK = 1800


class Line(NamedTuple):
    name: str
    passed: bool
    found: str
    count: int


def pick(copies: list[Copy], day: str) -> Copy:
    """Args:
        copies: every copy of one place, oldest first.
        day: newest, a day such as 2026-12-21, or a day with its time such as 2026-12-21T22:00.

    Returns:
        The newest good copy that fits; a copy saved before a restore only by its time.

    Raises:
        Failure: when no good copy fits.
    """
    good = [copy for copy in copies if copy.good]
    nights = [copy for copy in good if copy.kind == NIGHT]
    if day == NEWEST:
        fitting = nights
    else:
        fitting = [copy for copy in (good if "T" in day else nights) if day in (copy.name, copy.day)]
    if not fitting:
        raise Failure(f"no good copy fits {day}; make backup-list shows every copy")
    return fitting[-1]


def free_memory() -> int:
    for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    raise Failure("the kernel does not say how much memory is free")


def need_room(pool: Path, copy_bytes: int) -> None:
    """Args:
        pool: the folder of the storage pool.
        copy_bytes: the size of the copy.

    Raises:
        Failure: when memory or disk are too short for a second box.
    """
    if free_memory() < MEMORY + SPARE:
        raise Failure(
            f"only {free_memory() >> 20} MiB of memory are free, the second box needs {(MEMORY + SPARE) >> 20}; "
            "try again when walle is quiet"
        )
    free = shutil.disk_usage(pool).free
    if free < copy_bytes * 11 // 10:
        raise Failure(f"the storage pool has {free >> 30} GiB free, the copy needs {copy_bytes * 11 // 10 >> 30} GiB")


def remove() -> None:
    projects = json.loads(call(["incus", "query", "/1.0/projects"]))
    if f"/1.0/projects/{NAME}" not in projects:
        return
    box = Box(NAME, NAME)
    if box.exists():
        box.incus("delete", NAME, "--force")
    call(["incus", "project", "delete", NAME])


def options(settings: dict[str, str]) -> list[str]:
    return [part for key, value in settings.items() for part in ("-c", f"{key}={value}")]


def build(repo: Repo, copy: Copy, state: dict) -> Box:
    """Args:
        repo: where the copy lies.
        copy: the copy to bring to life.
        state: what Incus says about walle's own box; the second one gets the same disk, limit included.

    Returns:
        The second box, filled but not started. Its project blocks every network card.

    Raises:
        Failure: when a part of the copy is damaged or missing.
    """
    call(["incus", "project", "create", NAME, *options(WALLS)])
    settings, disk = state["expanded_config"], state["expanded_devices"]["root"]
    chosen = {key: settings[key] for key in KEYS if key in settings}
    chosen |= {"boot.autostart": "false", "limits.memory": str(MEMORY), "limits.processes": str(PROCESSES)}
    chosen["raw.lxc"] = f"lxc.init.cmd = {INIT}"
    limit = ["--device", f"root,size={disk['size']}"] if "size" in disk else []
    box = Box(NAME, NAME)
    box.incus("create", "--empty", NAME, "--storage", disk["pool"], "--no-profiles", *limit, *options(chosen))
    box.incus("config", "set", NAME, f"{OWNER}={unpack_owners(copy.owners)}")
    root = box.root()
    root.mkdir(exist_ok=True)
    try:
        repo.restic("restore", f"{copy.id}:{copy.path}", "--target", str(root), "--sparse")
    except Failure as error:
        raise Failure(f"the copy of {copy.name} came back incomplete: {error}") from error
    return box


@contextlib.contextmanager
def second_box(config: Config, copy: Copy) -> Iterator[Box]:
    """Args:
        config: the settings.
        copy: the copy to bring to life.

    Returns:
        The second box, not yet started. It is removed at the end, also after an error.
    """
    remove()
    own = Box(config.box, config.project)
    own.pool()
    repo = Repo(config.folder)
    size = json.loads(repo.restic("stats", "--no-lock", "--json", "--mode", "restore-size", copy.id))["total_size"]
    need_room(own.disk(), size)
    try:
        yield build(repo, copy, own.query())
    finally:
        with contextlib.suppress(Failure):
            remove()


def wake(box: Box) -> None:
    """Args:
        box: the second box; only its base system starts, no service of walle.

    Raises:
        Failure: when the copy holds no system that starts.
    """
    box.incus("start", box.name)
    for _ in range(WAKING):
        with contextlib.suppress(Failure):
            box.run("systemctl", "is-active", "--quiet", BASE, timeout=QUICK)
            return
        time.sleep(1)
    raise Failure(f"the base system of the copy did not start within {WAKING} seconds")


def examine(config: Config, box: Box) -> list[Line]:
    """Args:
        config: the settings.
        box: the second box, running.

    Returns:
        One line per check: its name, whether it passed, what was found and how many of it.

    Raises:
        Failure: when the answer is not one line for each check.
    """
    script = pkgutil.get_data(__package__, "inside.py")
    question = pkgutil.get_data(__package__, "messages.sql").decode()
    out = box.run("python3", "-I", "-", config.agent_data, config.database_container, question, stdin=script, timeout=CHECK)
    try:
        answer = json.loads(out.strip().splitlines()[-1])
        lines = [
            Line(str(name), passed is True, clean(str(found))[:LONGEST], int(count))
            for name, passed, found, count in answer
        ]
    except (ValueError, IndexError, TypeError) as error:
        raise Failure("the second box gave no readable answer") from error
    if tuple(line.name for line in lines) != CHECKS:
        raise Failure("the second box did not answer every check")
    return lines


def judge(copy: Copy, lines: list[Line]) -> None:
    """Args:
        copy: the copy in the second box.
        lines: the results of its checks, which are printed as a table.

    Raises:
        Failure: when one check did not pass.
    """
    rows = [("Check", "Result", "Found"), *((line.name, "ok" if line.passed else "FAIL", line.found) for line in lines)]
    print(f"The copy of {copy.name} in a second box without network:")
    print("\n".join(f"{name:<10} {result:<7} {found}" for name, result, found in rows), flush=True)
    wrong = [line.found for line in lines if not line.passed]
    if wrong:
        raise Failure(f"the copy of {copy.name} did not pass: {'; '.join(wrong)}")


def compare(copy: Copy, lines: list[Line], before: dict[str, int]) -> None:
    """Args:
        copy: the copy in the second box.
        lines: the results of its checks.
        before: the counts of the last test. The new ones take their place.

    Raises:
        Failure: when more than half of something is gone since then.
    """
    counts = {line.name: line.count for line in lines}
    note({"trial": {**read_state()["trial"], "counts": counts}})
    gone = [name for name, count in before.items() if count >= FEW and name in counts and counts[name] < count / 2]
    if gone:
        found = "; ".join(f"{name}: {counts[name]}, it was {before[name]}" for name in gone)
        raise Failure(f"the copy of {copy.name} holds much less than the one tested before. {found}")


def trial(config: Config, day: str) -> str:
    """Args:
        config: the settings.
        day: newest or the day of a copy.

    Returns:
        A sentence with the result.

    Raises:
        Failure: when the copy does not come to life, deleted people cannot be taken out of it or one check fails.
    """
    now = datetime.datetime.now().astimezone().isoformat()
    try:
        copy = pick(Repo(config.folder).copies(), day)
        with named(), second_box(config, copy) as box:
            wake(box)
            withdrawn.rehearse(config, box)
            lines = examine(config, box)
            judge(copy, lines)
            compare(copy, lines, read_state()["trial"]["counts"])
    except Failure as error:
        note({"trial": {**read_state()["trial"], "at": now, "ok": False, "why": error.short}, "testing": ""})
        raise
    note({"trial": {**read_state()["trial"], "at": now, "ok": True, "why": "", "passed": now}, "testing": ""})
    return f"OK: the copy of {copy.name} came to life"
