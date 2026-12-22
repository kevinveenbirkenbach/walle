import contextlib
import glob
import json
import os
import stat
from pathlib import Path

from .settings import GuestError
from .shared import put

PROC = Path("/proc")
RIGHTS = 0o777
CLOSED = 0o000


def rooms():
    """
    Returns:
        The root folder of every container as the box sees it; its first process stands for it and lives as long as it does.
    """
    found = {}
    for process in sorted((path for path in PROC.iterdir() if path.name.isdigit()), key=lambda path: int(path.name)):
        with contextlib.suppress(OSError):
            found.setdefault(os.readlink(process / "ns" / "mnt"), str(process / "root"))
    return list(found.values())


def change(path, mode):
    # Exception: the root of a container could put a link to a file of the box in place of the device, so no link is followed there.
    handle = os.open(path, os.O_PATH | (os.O_NOFOLLOW if path.startswith(f"{PROC}/") else 0))
    try:
        os.chmod(f"/proc/self/fd/{handle}", mode)
    finally:
        os.close(handle)


def opened(patterns):
    """
    Args:
        patterns: device files, as patterns.

    Returns:
        Path to its rights, for every device file somebody may open; a container has device files of its own.
    """
    found, seen = {}, set()
    for room in ("", *rooms()):
        for path in sorted(path for pattern in patterns for path in glob.glob(f"{room}{pattern}")):
            with contextlib.suppress(OSError):
                info = os.lstat(path) if room else os.stat(path)
                plain = stat.S_ISCHR(info.st_mode) if room else not stat.S_ISDIR(info.st_mode)
                if plain and info.st_mode & RIGHTS and (info.st_dev, info.st_ino) not in seen:
                    found[path] = stat.S_IMODE(info.st_mode)
                seen.add((info.st_dev, info.st_ino))
    return found


def recall(settings):
    try:
        kept = json.loads(settings.nodes_file.read_text(encoding="utf-8"))
        return {path: int(mode) for path, mode in kept.items()}
    except (FileNotFoundError, ValueError, AttributeError, TypeError):
        return {}


def shut(settings):
    """
    Args:
        settings: the Settings; every device file loses its rights, so nobody but root can open it.

    Raises:
        GuestError: a device file keeps its rights.
        OSError: the rights cannot be written down; the files are closed all the same.
    """
    found = opened(settings.devices)
    if not found:
        return
    stuck = []
    try:
        put(settings.nodes_file, json.dumps({**recall(settings), **found}), 0o600)
    finally:
        for path in found:
            try:
                change(path, CLOSED)
            except FileNotFoundError:
                continue
            except OSError:
                stuck.append(path)
    if stuck:
        raise GuestError(f"The rights of {', '.join(stuck)} cannot be taken away.")


def release(settings):
    """
    Args:
        settings: the Settings.

    Raises:
        GuestError: a device file stays closed.
    """
    kept, stuck = recall(settings), []
    paths = {*kept, *(path for pattern in settings.devices for path in glob.glob(pattern))}
    for path in sorted(paths):
        with contextlib.suppress(FileNotFoundError, NotADirectoryError):
            # Exception: a device that was plugged in again has new rights, and those are the right ones.
            if os.stat(path).st_mode & RIGHTS:
                continue
            if path in kept:
                change(path, kept[path])
            else:
                stuck.append(path)
    settings.nodes_file.unlink(missing_ok=True)
    if stuck:
        raise GuestError(f"{', '.join(stuck)} stays closed until the box restarts.")
