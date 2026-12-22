from __future__ import annotations

import contextlib
import fcntl
import os
import selectors
import signal
import subprocess
import tempfile
import time
from collections.abc import Iterator, Sequence
from pathlib import Path

LOCK = Path("/run/walle-backup.lock")
PAUSE = 20
TAIL = 600
SHORT = 240
MOST = 64 << 20
BLOCK = 1 << 16


def clean(text: str) -> str:
    """Args:
        text: text of the box or of the server.

    Returns:
        The text without signs that steer a terminal.
    """
    return "".join(sign if sign.isprintable() or sign == "\n" else "?" for sign in text)


class Failure(Exception):
    def __init__(self, text: str):
        super().__init__(clean(text))

    @property
    def short(self) -> str:
        return str(self).partition("\n")[0][:SHORT]


def heard(process: subprocess.Popen, end: float | None) -> dict[str, bytes]:
    """Args:
        process: a command that was just started.
        end: when to stop it, as time.monotonic() counts.

    Returns:
        What it wrote to its output and as errors.

    Raises:
        TimeoutError: when it is not done then.
        Failure: when it writes without end.
    """
    said = {"out": bytearray(), "err": bytearray()}
    with selectors.DefaultSelector() as ears:
        ears.register(process.stdout, selectors.EVENT_READ, "out")
        ears.register(process.stderr, selectors.EVENT_READ, "err")
        while ears.get_map():
            ready = ears.select(None if end is None else max(0, end - time.monotonic()))
            if not ready:
                raise TimeoutError
            for key, _ in ready:
                block = os.read(key.fd, BLOCK)
                said[key.data] += block
                if not block:
                    ears.unregister(key.fileobj)
                if len(said[key.data]) > MOST:
                    raise Failure(f"wrote more than {MOST >> 20} MiB and was stopped")
    process.wait(None if end is None else max(1, end - time.monotonic()))
    return {name: bytes(text) for name, text in said.items()}


def launch(args: Sequence[str], stdin: bytes | None, env: dict[str, str] | None, cwd: Path | None) -> subprocess.Popen:
    with tempfile.TemporaryFile() as source:
        source.write(b"" if stdin is None else stdin)
        source.seek(0)
        return subprocess.Popen(
            list(args),
            stdin=source,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={**os.environ, **(env or {})},
            cwd=cwd,
            start_new_session=True,
        )


def call(
    args: Sequence[str],
    *,
    stdin: bytes | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
    cwd: Path | None = None,
) -> str:
    """Args:
        args: the command and its arguments.
        stdin: bytes the command reads, none when left out.
        env: variables added to the environment.
        timeout: seconds after which the command is stopped.
        cwd: the folder the command works in.

    Returns:
        The standard output as text.

    Raises:
        Failure: when the command is missing, runs too long, writes without end or ends with an error.
    """
    name = " ".join(args[:2])
    end = None if timeout is None else time.monotonic() + timeout
    try:
        process = launch(args, stdin, env, cwd)
    except FileNotFoundError as error:
        raise Failure(f"{args[0]} is not installed") from error
    with process:
        try:
            said = heard(process, end)
        except (TimeoutError, subprocess.TimeoutExpired) as error:
            raise Failure(f"{name} did not finish within {timeout:.0f} seconds") from error
        except Failure as error:
            raise Failure(f"{name} {error}") from error
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
    if process.returncode != 0:
        detail = (said["err"] or said["out"]).decode(errors="replace").strip()[-TAIL:]
        raise Failure(f"{name} ended with status {process.returncode}: {detail}")
    return said["out"].decode(errors="replace")


@contextlib.contextmanager
def named() -> Iterator[None]:
    """Raises:
        Failure: when a file or a disk gives an error; the reason names it.
    """
    try:
        yield
    except OSError as error:
        raise Failure(str(error)) from error


def taken(handle: int) -> bool:
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


@contextlib.contextmanager
def single(patience: float) -> Iterator[None]:
    """Args:
        patience: seconds to wait for another run.

    Raises:
        Failure: when another run still holds the lock then.
    """
    end = time.monotonic() + patience
    handle = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        while not taken(handle):
            if time.monotonic() >= end:
                holder = os.pread(handle, TAIL, 0).decode(errors="replace").strip()
                raise Failure(f"another run is at work: {holder}; this one stops and changes nothing")
            time.sleep(min(PAUSE, patience))
        os.ftruncate(handle, 0)
        os.write(handle, f"process {os.getpid()}".encode())
        yield
    finally:
        os.close(handle)
