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
DOWN = ("inactive", "failed")
UP = ("active",)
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


def state(unit):
    return systemctl("show", "--property=ActiveState", "--value", unit)


def running(units):
    return [unit for unit in units if state(unit) not in DOWN]


def late(units, wanted):
    """
    Args:
        units: the services to wait for.
        wanted: states that end the wait.

    Returns:
        The services that are in no such state when the time is up.
    """
    end = time.monotonic() + SECONDS
    while True:
        waiting = [unit for unit in units if state(unit) not in wanted]
        if not waiting or time.monotonic() > end:
            return waiting
        time.sleep(PAUSE)


def condition(settings, unit):
    return settings.unit_dir / f"{unit}.d" / DROP_IN


def stop(settings):
    """
    Args:
        settings: the Settings; every unit stops and cannot start while the mute file is there.

    Raises:
        GuestError: a unit does not stop.
    """
    if not settings.units:
        return
    for unit in settings.units:
        path = condition(settings, unit)
        path.parent.mkdir(parents=True, exist_ok=True)
        put(path, f"[Unit]\nConditionPathExists=!{settings.mute}\n", READABLE)
    systemctl("daemon-reload")
    systemctl("stop", "--no-block", *settings.units)
    if stuck := late(settings.units, DOWN):
        raise GuestError(f"The service {', '.join(stuck)} does not stop.")


def start(settings, units):
    """
    Args:
        settings: the Settings.
        units: the services that ran before guest mode.

    Raises:
        GuestError: a service does not run again.
    """
    closed = list(dict.fromkeys([*settings.units, *units]))
    for path in [condition(settings, unit) for unit in closed]:
        path.unlink(missing_ok=True)
        if path.parent.is_dir() and not any(path.parent.iterdir()):
            path.parent.rmdir()
    if closed:
        systemctl("daemon-reload")
    if units:
        systemctl("start", "--no-block", *units)
    if dead := late(units, UP):
        raise GuestError(f"The service {', '.join(dead)} does not run again yet.")


def entries(folder):
    """
    Args:
        folder: a memory folder.

    Returns:
        An iterator with path and open handle of the folder and of every folder and plain file in it.
    """
    for root, _folders, files, handle in os.fwalk(folder):
        yield root, handle
        for name in files:
            # Exception: the folder belongs to another user, who could put a link to a file of root here.
            with contextlib.suppress(OSError):
                file = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=handle)
                try:
                    yield os.path.join(root, name), file
                finally:
                    os.close(file)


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
    for folder in settings.memory_dirs:
        for _path, handle in entries(folder):
            os.fchmod(handle, mode_of(handle) & ~WRITE)
    missing = [folder for folder in settings.memory_dirs if not Path(folder).is_dir()]
    if missing:
        raise GuestError(f"The memory folder {', '.join(missing)} does not exist.")


def unlock(folders, kept):
    for folder in folders:
        for path, handle in entries(folder):
            if path in kept:
                os.fchmod(handle, kept[path])


def writable(settings):
    return [folder for folder in settings.memory_dirs if any(mode_of(handle) & WRITE for _path, handle in entries(folder))]
