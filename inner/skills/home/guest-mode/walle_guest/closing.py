import os
import stat
import subprocess
from pathlib import Path

from .settings import GuestError
from .shared import put

WRITE = 0o222
SECONDS = 20
DROP_IN = "walle-guest.conf"


def systemctl(*words):
    """
    Args:
        words: words after systemctl.

    Returns:
        True when it ended with 0.

    Raises:
        GuestError: systemctl is missing or hangs.
    """
    try:
        done = subprocess.run(["systemctl", *words], capture_output=True, timeout=SECONDS, check=False)
    except FileNotFoundError as error:
        raise GuestError("systemctl is missing, so no service can be stopped.") from error
    except subprocess.TimeoutExpired as error:
        raise GuestError(f"systemctl {' '.join(words)} hangs.") from error
    return done.returncode == 0


def running(units):
    return [unit for unit in units if systemctl("is-active", "--quiet", unit)]


def condition(settings, unit):
    return settings.unit_dir / f"{unit}.d" / DROP_IN


def stop(settings):
    """
    Args:
        settings: the Settings; every unit stops and cannot start while the mute file is there.

    Raises:
        GuestError: a unit does not stop.
    """
    for unit in settings.units:
        path = condition(settings, unit)
        path.parent.mkdir(parents=True, exist_ok=True)
        put(path, f"[Unit]\nConditionPathExists=!{settings.mute}\n")
    if settings.units:
        systemctl("daemon-reload")
    stuck = [unit for unit in settings.units if not systemctl("stop", unit)]
    if stuck:
        raise GuestError(f"The service {', '.join(stuck)} does not stop.")


def start(settings, units):
    for path in [condition(settings, unit) for unit in settings.units]:
        path.unlink(missing_ok=True)
        if path.parent.is_dir() and not any(path.parent.iterdir()):
            path.parent.rmdir()
    if settings.units:
        systemctl("daemon-reload")
    dead = [unit for unit in units if not systemctl("start", unit)]
    if dead:
        raise GuestError(f"The service {', '.join(dead)} does not start again.")


def rights(folders):
    """
    Args:
        folders: the memory folders.

    Returns:
        Folder to its rights; a missing folder is left out.
    """
    return {folder: stat.S_IMODE(os.stat(folder).st_mode) for folder in folders if Path(folder).is_dir()}


def lock(folders):
    missing = [folder for folder in folders if not Path(folder).is_dir()]
    for folder, mode in rights(folders).items():
        os.chmod(folder, mode & ~WRITE)
    if missing:
        raise GuestError(f"The memory folder {', '.join(missing)} does not exist.")


def unlock(kept):
    for folder, mode in kept.items():
        if Path(folder).is_dir():
            os.chmod(folder, mode)


def writable(folders):
    return [folder for folder, mode in rights(folders).items() if mode & WRITE]
