from __future__ import annotations

import contextlib
import datetime
import json
import pkgutil
import shutil
import time
from collections.abc import Iterator
from pathlib import Path

from .box import OWNER, QUICK, Box, unpack_owners
from .config import Config, note, read_state
from .repo import OWNERS, Copy, Repo
from .run import Failure, call

NAME = "walle-second"
MEMORY = 1 << 30
SPARE = 512 << 20
BASE = "basic.target"
INIT = f"/sbin/init systemd.unit={BASE}"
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


def pick(copies: list[Copy], day: str) -> Copy:
    """Args:
        copies: every copy of one place, oldest first.
        day: newest, a day such as 2026-12-21, or a day with its time such as 2026-12-21T22:00.

    Returns:
        The newest good copy that fits; a copy saved before a restore only by its time.

    Raises:
        Failure: when no good copy fits.
    """
    if day == "newest":
        fitting = [copy for copy in copies if copy.good and copy.kind == "night"]
    elif "T" in day:
        fitting = [copy for copy in copies if copy.good and copy.name == day]
    else:
        fitting = [copy for copy in copies if copy.good and copy.kind == "night" and copy.day == day]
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
        raise Failure(f"only {free_memory() >> 20} MiB of memory are free, the second box needs {(MEMORY + SPARE) >> 20}")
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


def build(repo: Repo, copy: Copy, pool: str, settings: dict[str, str]) -> Box:
    """Args:
        repo: where the copy lies.
        copy: the copy to bring to life.
        pool: the storage pool of the second box.
        settings: the settings of walle's own box.

    Returns:
        The second box, filled but not started. Its project blocks every network card.

    Raises:
        Failure: when a part of the copy is damaged or missing.
    """
    walls = [part for key, value in WALLS.items() for part in ("-c", f"{key}={value}")]
    call(["incus", "project", "create", NAME, *walls])
    owners = [unpack_owners(tag.removeprefix(OWNERS)) for tag in copy.tags if tag.startswith(OWNERS)]
    if not owners:
        raise Failure(f"the copy of {copy.name} does not say whom its files belong to")
    chosen = {key: settings[key] for key in KEYS if key in settings}
    chosen |= {"boot.autostart": "false", "limits.memory": str(MEMORY), "raw.lxc": f"lxc.init.cmd = {INIT}"}
    options = [part for key, value in chosen.items() for part in ("-c", f"{key}={value}")]
    box = Box(NAME, NAME)
    box.incus("create", "--empty", NAME, "--storage", pool, "--no-profiles", *options)
    box.incus("config", "set", NAME, f"{OWNER}={owners[0]}")
    root = box.root()
    root.mkdir(exist_ok=True)
    try:
        repo.restic("restore", f"{copy.id}:{copy.path}", "--target", str(root), "--sparse")
    except Failure as error:
        raise Failure(f"the copy of {copy.name} did not come back whole: {error}") from error
    return box


@contextlib.contextmanager
def second_box(config: Config, copy: Copy) -> Iterator[Box]:
    """Args:
        config: the settings.
        copy: the copy to bring to life.

    Yields:
        The second box, not yet started. It is removed at the end, also after an error.
    """
    remove()
    own = Box(config.box, config.project)
    pool = own.pool()
    repo = Repo(config.folder)
    size = json.loads(repo.restic("stats", "--no-lock", "--json", "--mode", "restore-size", copy.id))["total_size"]
    need_room(own.disk(), size)
    try:
        yield build(repo, copy, pool, own.query()["expanded_config"])
    finally:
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


def examine(config: Config, box: Box) -> list[tuple[str, bool, str]]:
    """Args:
        config: the settings.
        box: the second box, running.

    Returns:
        One line per check: its name, whether it passed, and what was found.
    """
    script = pkgutil.get_data(__package__, "inside.py")
    out = box.run("python3", "-I", "-", config.agent_data, config.database_container, stdin=script, timeout=CHECK)
    try:
        lines = json.loads(out.strip().splitlines()[-1])
        return [(str(name), passed is True, str(found)) for name, passed, found in lines]
    except (ValueError, IndexError) as error:
        raise Failure("the second box gave no readable answer") from error


def judge(copy: Copy, lines: list[tuple[str, bool, str]]) -> None:
    """Args:
        copy: the copy in the second box.
        lines: the results of its checks, which are printed as a table.

    Raises:
        Failure: when one check did not pass.
    """
    rows = [("Check", "Result", "Found"), *((name, "ok" if passed else "FAIL", found) for name, passed, found in lines)]
    print(f"The copy of {copy.name} in a second box without network:")
    print("\n".join(f"{name:<10} {result:<7} {found}" for name, result, found in rows), flush=True)
    wrong = [found for _, passed, found in lines if not passed]
    if wrong:
        raise Failure(f"the copy of {copy.name} did not pass: {'; '.join(wrong)}")


def trial(config: Config, day: str) -> str:
    """Args:
        config: the settings.
        day: newest or the day of a copy.

    Returns:
        A sentence with the result.

    Raises:
        Failure: when the copy does not come to life or one check fails.
    """
    now = datetime.datetime.now().astimezone().isoformat()
    before = read_state()["trial"]
    try:
        copy = pick(Repo(config.folder).copies(), day)
        with second_box(config, copy) as box:
            wake(box)
            judge(copy, examine(config, box))
    except Failure as error:
        note({"trial": {**before, "at": now, "ok": False, "why": error.short}})
        raise
    note({"trial": {"at": now, "ok": True, "why": "", "passed": now}})
    return f"OK: the copy of {copy.name} came to life"
