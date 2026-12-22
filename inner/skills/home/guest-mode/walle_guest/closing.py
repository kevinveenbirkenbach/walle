import contextlib
import os
import stat
import subprocess
import time
from pathlib import Path

from .settings import GuestError
from .shared import READABLE, put

WRITE = 0o222
SECONDS = 20
PAUSE = 0.1
DOWN = {"inactive", "failed"}
UP = {"active", "oneshot"}
FACTS = "--property=LoadState,ActiveState,Type"
DROP_IN = "walle-guest.conf"


def systemctl(*words):
    """
    Args:
        words: words after systemctl.

    Returns:
        What it printed.

    Raises:
        GuestError: systemctl is missing or hangs.
    """
    try:
        return subprocess.run(["systemctl", *words], capture_output=True, text=True, timeout=SECONDS, check=False).stdout.strip()
    except FileNotFoundError as error:
        raise GuestError("systemctl is missing, so no service can be stopped.") from error
    except subprocess.TimeoutExpired as error:
        raise GuestError(f"systemctl {' '.join(words)} hangs.") from error


def facts(unit):
    return set(systemctl("show", FACTS, "--value", unit).split())


def running(units):
    return [unit for unit in units if not facts(unit) & DOWN]


def unknown(units):
    return [unit for unit in units if "not-found" in facts(unit)]


def late(units, wanted):
    """
    Args:
        units: the services to wait for.
        wanted: facts of which one ends the wait.

    Returns:
        The services that have none of them when the time is up.
    """
    end = time.monotonic() + SECONDS
    while True:
        waiting = [unit for unit in units if not facts(unit) & wanted]
        if not waiting or time.monotonic() > end:
            return waiting
        time.sleep(PAUSE)


def stop(settings):
    """
    Args:
        settings: the Settings; every unit gets time to stop and cannot start while the mute file is there.
    """
    if not settings.units:
        return
    for unit in settings.units:
        path = settings.unit_dir / f"{unit}.d" / DROP_IN
        path.parent.mkdir(parents=True, exist_ok=True)
        put(path, f"[Unit]\nConditionPathExists=!{settings.mute}\n", READABLE)
    systemctl("daemon-reload")
    systemctl("stop", "--no-block", *settings.units)
    late(settings.units, DOWN)


def watch(settings):
    # Exception: a keeper that is just about to end after an off counts as running, so a start would do nothing.
    systemctl("restart", "--no-block", settings.keeper)


def start(settings, units):
    """
    Args:
        settings: the Settings.
        units: the services that ran before guest mode.

    Raises:
        GuestError: a service does not run again.
    """
    closed = list(settings.unit_dir.glob(f"*.d/{DROP_IN}"))
    for path in closed:
        path.unlink()
        if not any(path.parent.iterdir()):
            path.parent.rmdir()
    if closed:
        systemctl("daemon-reload")
    if units:
        systemctl("start", "--no-block", *units)
    if dead := late(units, UP):
        raise GuestError(f"The service {', '.join(dead)} does not run again yet.")


def walk(folder):
    return os.fwalk(folder) if Path(folder).is_dir() else ()


def entries(folder):
    """
    Args:
        folder: a memory folder.

    Returns:
        An iterator with path and open handle of the folder and of every folder and plain file in it.
    """
    for root, _folders, files, handle in walk(folder):
        yield root, handle
        for name in files:
            # Exception: the folder belongs to another user, who could put a link to a file of root here.
            with contextlib.suppress(OSError):
                file = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=handle)
                try:
                    yield os.path.join(root, name), file
                finally:
                    os.close(file)


def links(folder):
    if Path(folder).is_symlink():
        yield folder
    for root, folders, files, _handle in walk(folder):
        yield from filter(os.path.islink, [os.path.join(root, name) for name in [*folders, *files]])


def mode_of(handle):
    return stat.S_IMODE(os.fstat(handle).st_mode)


def rights(folders):
    """
    Args:
        folders: the memory folders.

    Returns:
        Path to its rights, for all that lies in the memory folders; a missing folder is left out.
    """
    return {path: mode_of(handle) for folder in folders for path, handle in entries(folder)}


def lock(settings):
    """
    Args:
        settings: the Settings; everything in the memory folders loses its write right.

    Returns:
        Path to the rights it had, for all that lost some.
    """
    taken = {}
    for folder in settings.memory_dirs:
        for path, handle in entries(folder):
            mode = mode_of(handle)
            # Exception: one file that cannot be changed must not keep the others open; still_open names its folder.
            with contextlib.suppress(OSError):
                if mode & WRITE:
                    os.fchmod(handle, mode & ~WRITE)
                    taken[path] = mode
    return taken


def takes_memories(folder):
    return any(mode_of(handle) & WRITE for _path, handle in entries(folder))


def files(folders):
    """
    Args:
        folders: the memory folders.

    Returns:
        Device and number of every plain file in them, to its path.
    """
    found = {}
    for folder in folders:
        for path, handle in entries(folder):
            info = os.fstat(handle)
            if stat.S_ISREG(info.st_mode):
                found[info.st_dev, info.st_ino] = path
    return found


def unlock(folders, kept):
    """
    Args:
        folders: the memory folders.
        kept: path to the rights it had before guest mode.

    Raises:
        GuestError: something does not take new memories again.
    """
    stuck = []
    for folder in folders:
        for path, handle in entries(folder):
            try:
                if path in kept:
                    os.fchmod(handle, kept[path])
            except OSError:
                stuck.append(path)
    if stuck:
        raise GuestError(f"{', '.join(stuck)} does not open again.")


def still_open(settings):
    """
    Args:
        settings: the Settings.

    Returns:
        Why a service may still run or a memory may still be written, one text each.
    """
    problems = [f"systemd does not know {unit}" for unit in unknown(settings.units)]
    problems += [f"{unit} still runs" for unit in running(settings.units)]
    if not running([settings.keeper]):
        problems.append(f"nobody watches for a new device, because {settings.keeper} does not run")
    for folder in settings.memory_dirs:
        if not Path(folder).is_dir():
            problems.append(f"the memory folder {folder} does not exist")
        elif takes_memories(folder):
            problems.append(f"{folder} still takes new memories")
        problems += [f"{link} is a link, so what it points to stays open" for link in links(folder)]
    return problems
