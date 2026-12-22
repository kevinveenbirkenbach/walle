import fcntl
import os
import subprocess

LOCK = "/run/homedisk.lock"


class RefusedError(Exception):
    pass


def attempt(command, secret=b""):
    """
    Args:
        command: program and arguments.
        secret: bytes the program reads from its standard input.

    Returns:
        The finished process, whatever its exit status.

    Raises:
        RefusedError: the program is not installed.
    """
    try:
        return subprocess.run(command, input=secret, capture_output=True, check=False)
    except FileNotFoundError:
        raise RefusedError(f"{command[0]} is not installed on this computer") from None


def run(command, secret=b""):
    """
    Args:
        command: program and arguments.
        secret: bytes the program reads from its standard input.

    Returns:
        Its standard output as text.

    Raises:
        RefusedError: the program is not installed or fails.
    """
    result = attempt(command, secret)
    if result.returncode != 0:
        reason = result.stderr.decode(errors="replace").strip()
        raise RefusedError(
            f"{command[0]} ended with status {result.returncode}: {reason}"
        )
    return result.stdout.decode(errors="surrogateescape")


def lock():
    """
    Returns:
        The open lock file; closing it releases the lock.

    Raises:
        RefusedError: another disk command holds the lock.
    """
    handle = os.fdopen(os.open(LOCK, os.O_RDWR | os.O_CREAT, 0o600), "r+")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        raise RefusedError("another disk command is still running") from None
    return handle


def printable(text):
    """
    Args:
        text: a name read from a disk.

    Returns:
        The name with every character replaced that could steer a terminal.
    """
    return "".join(char if char.isprintable() else "?" for char in text)


def human(size):
    """
    Args:
        size: bytes.

    Returns:
        The size in the decimal units printed on a disk's box.
    """
    for unit, digits, step in (("kB", 0, 1e3), ("MB", 0, 1e6), ("GB", 1, 1e9)):
        if size < step * 1000:
            return f"{size / step:.{digits}f} {unit}"
    return f"{size / 1e12:.1f} TB"
