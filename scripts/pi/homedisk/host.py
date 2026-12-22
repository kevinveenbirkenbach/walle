import fcntl
import os
import signal
import subprocess
from contextlib import contextmanager

LOCK = "/run/homedisk.lock"
STOPS = (signal.SIGINT, signal.SIGHUP, signal.SIGTERM)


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
    # Exception: cryptsetup lifts a blocked signal, so Ctrl-C must not reach it at all
    apart = signal.SIGINT in signal.pthread_sigmask(signal.SIG_BLOCK, ())
    try:
        return subprocess.run(
            command,
            input=secret,
            capture_output=True,
            check=False,
            start_new_session=apart,
        )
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
        raise RefusedError(
            f"{command[0]} ended with status {result.returncode}: {reason_of(result)}"
        )
    return result.stdout.decode(errors="surrogateescape")


def reason_of(result):
    """
    Args:
        result: a finished process.

    Returns:
        What it said on its standard error, in one line.
    """
    return " ".join(result.stderr.decode(errors="replace").split())


def stop(_number, _frame):
    """
    Raises:
        KeyboardInterrupt: always; a second signal must not stop the closing.
    """
    for number in STOPS:
        signal.signal(number, signal.SIG_IGN)
    raise KeyboardInterrupt


def raise_if_stopped():
    """
    Raises:
        KeyboardInterrupt: a signal came before, and an error in the closing
            after it took its place.
    """
    if signal.getsignal(signal.SIGINT) is signal.SIG_IGN:
        raise KeyboardInterrupt


@contextmanager
def undisturbed():
    """
    Returns:
        A context for opening and closing a disk: a signal waits until it is
        over, also for the programs started in it.
    """
    before = signal.pthread_sigmask(signal.SIG_BLOCK, STOPS)
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, before)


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


def told(value, nothing):
    """
    Args:
        value: what a disk says about itself; None or empty when it says nothing.
        nothing: what is printed then.

    Returns:
        The text, safe to print.
    """
    if not value:
        return nothing
    return printable(value.strip())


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
