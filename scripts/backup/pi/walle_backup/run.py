from __future__ import annotations

import contextlib
import fcntl
import os
import subprocess
from collections.abc import Iterator, Sequence
from pathlib import Path

LOCK = Path("/run/lock/walle-backup.lock")
TAIL = 600
SHORT = 240


class Failure(Exception):
    @property
    def short(self) -> str:
        return str(self).partition("\n")[0][:SHORT]


def call(
    args: Sequence[str],
    *,
    stdin: bytes | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
) -> str:
    """Args:
        args: the command and its arguments.
        stdin: bytes the command reads, none when left out.
        env: variables added to the environment.
        timeout: seconds after which the command is stopped.

    Returns:
        The standard output as text.

    Raises:
        Failure: when the command is missing, runs too long or ends with an error.
    """
    name = " ".join(args[:2])
    try:
        done = subprocess.run(
            list(args),
            input=stdin,
            stdin=subprocess.DEVNULL if stdin is None else None,
            capture_output=True,
            env={**os.environ, **(env or {})},
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as error:
        raise Failure(f"{args[0]} is not installed") from error
    except subprocess.TimeoutExpired as error:
        raise Failure(f"{name} did not finish within {timeout:.0f} seconds") from error
    if done.returncode != 0:
        detail = (done.stderr or done.stdout).decode(errors="replace").strip()[-TAIL:]
        raise Failure(f"{name} ended with status {done.returncode}: {detail}")
    return done.stdout.decode(errors="replace")


@contextlib.contextmanager
def named() -> Iterator[None]:
    """Raises:
        Failure: when a file or a disk gives an error; the reason names it.
    """
    try:
        yield
    except OSError as error:
        raise Failure(str(error)) from error


@contextlib.contextmanager
def single() -> Iterator[None]:
    """Raises:
        Failure: when another run holds the lock.
    """
    handle = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            holder = os.read(handle, TAIL).decode(errors="replace").strip()
            raise Failure(f"another run is at work: {holder}; this one stops and changes nothing") from error
        os.ftruncate(handle, 0)
        os.write(handle, f"process {os.getpid()}".encode())
        yield
    finally:
        os.close(handle)
