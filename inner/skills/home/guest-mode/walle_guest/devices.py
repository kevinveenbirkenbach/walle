import contextlib
import glob
import json
import os
import stat

from .settings import GuestError
from .shared import put

RIGHTS = 0o777
CLOSED = 0o000


def opened(patterns):
    """
    Args:
        patterns: device files, as patterns.

    Returns:
        Path to its rights, for every device file somebody may open.
    """
    found = {}
    for path in sorted(path for pattern in patterns for path in glob.glob(pattern)):
        with contextlib.suppress(FileNotFoundError):
            mode = os.stat(path).st_mode
            if not stat.S_ISDIR(mode) and mode & RIGHTS:
                found[path] = stat.S_IMODE(mode)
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
                os.chmod(path, CLOSED)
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
        with contextlib.suppress(FileNotFoundError):
            # Exception: a device that was plugged in again has new rights, and those are the right ones.
            if os.stat(path).st_mode & RIGHTS:
                continue
            if path in kept:
                os.chmod(path, kept[path])
            else:
                stuck.append(path)
    settings.nodes_file.unlink(missing_ok=True)
    if stuck:
        raise GuestError(f"{', '.join(stuck)} stays closed until the box restarts.")
