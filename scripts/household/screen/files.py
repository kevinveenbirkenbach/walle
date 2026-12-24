from __future__ import annotations

import errno
import os
import stat
from pathlib import Path


def plain(path: Path) -> int:
    """Args:
        path: a file that a less trusted user may have put there.

    Returns:
        A descriptor that reads this file. A link at the last part of the path is not followed, and a pipe is not waited for.

    Raises:
        OSError: the path is missing, a link, a folder, a pipe or a device.
    """
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
        os.close(descriptor)
        raise OSError(errno.EINVAL, "is no regular file", str(path))
    return descriptor


def small(path: Path, limit: int) -> bytes:
    """Args:
        path: a file that a less trusted user may have put there.
        limit: the most bytes it may hold.

    Returns:
        Its bytes.

    Raises:
        OSError: the path is no regular file, cannot be read or holds more than the limit.
    """
    with os.fdopen(plain(path), "rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise OSError(errno.EFBIG, f"holds more than {limit} bytes", str(path))
    return data
