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


def number_of(info):
    """
    Args:
        info: the state of a file.

    Returns:
        The number of a character device; for every other file one below zero that no other file beside it has.
    """
    return info.st_rdev if stat.S_ISCHR(info.st_mode) else -info.st_ino


def change(path, mode, number):
    """
    Args:
        path: a device file.
        mode: its new rights.
        number: what number_of said about it when it was looked at.

    Returns:
        False when something else lies there by now; its rights stay as they are.
    """
    handle = os.open(path, os.O_PATH | (os.O_NOFOLLOW if path.startswith(f"{PROC}/") else 0))
    try:
        same = number_of(os.fstat(handle)) == number
        if same:
            os.chmod(f"/proc/self/fd/{handle}", mode)
        return same
    finally:
        os.close(handle)


def matching(room, patterns, look):
    """
    Args:
        room: the root folder of a container, or an empty text for the box itself.
        patterns: device files, as patterns.
        look: os.stat, or os.lstat where a link is not to be followed.

    Returns:
        Path and state of every file there, in order.
    """
    found = []
    for path in sorted(path for pattern in patterns for path in glob.glob(f"{room}{pattern}")):
        with contextlib.suppress(OSError):
            found.append((path, look(path)))
    return found


def everywhere(patterns):
    """
    Args:
        patterns: device files, as patterns.

    Returns:
        Path and state of every device file; a container has device files of its own. There only the devices count that
        the box has too.
    """
    own = [(path, info) for path, info in matching("", patterns, os.stat) if not stat.S_ISDIR(info.st_mode)]
    numbers = {number_of(info) for _, info in own if stat.S_ISCHR(info.st_mode)}
    inside = [entry for room in rooms() for entry in matching(room, patterns, os.lstat)]
    return [*own, *((path, info) for path, info in inside if number_of(info) in numbers)]


def opened(patterns):
    """
    Args:
        patterns: device files, as patterns.

    Returns:
        Path to its rights and its number, for every device file somebody may open.
    """
    found, seen = {}, set()
    for path, info in everywhere(patterns):
        if info.st_mode & RIGHTS and (info.st_dev, info.st_ino) not in seen:
            found[path] = stat.S_IMODE(info.st_mode), number_of(info)
        seen.add((info.st_dev, info.st_ino))
    return found


def recall(settings):
    try:
        kept = json.loads(settings.nodes_file.read_text(encoding="utf-8"))
        return {path: (int(mode), int(number)) for path, (mode, number) in kept.items()}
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
        for path, (_mode, number) in found.items():
            try:
                if not change(path, CLOSED, number):
                    stuck.append(path)
            except FileNotFoundError:
                continue
            except OSError:
                stuck.append(path)
    if stuck:
        raise GuestError(f"The rights of {', '.join(stuck)} cannot be taken away.")


def release(settings):
    """
    Args:
        settings: the Settings; every device file guest mode closed gets its rights back.
    """
    for path, (mode, number) in sorted(recall(settings).items()):
        with contextlib.suppress(FileNotFoundError, NotADirectoryError):
            if not os.stat(path).st_mode & RIGHTS:
                change(path, mode, number)
    settings.nodes_file.unlink(missing_ok=True)


def closed(settings):
    """
    Args:
        settings: the Settings.

    Returns:
        The device files of the box that nobody but root can open.
    """
    found = []
    for path in sorted(path for pattern in settings.devices for path in glob.glob(pattern)):
        with contextlib.suppress(OSError):
            mode = os.stat(path).st_mode
            if not stat.S_ISDIR(mode) and not mode & RIGHTS:
                found.append(path)
    return found
