from __future__ import annotations

import ctypes
import errno
import json
import os
import re
import stat
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

BY = "voice"
IDLE, LISTENING, THINKING, SPEAKING, MUTED = "idle", "listening", "thinking", "speaking", "muted"
GUEST, HOT, UNREADABLE = "guest", "hot", "unreadable"
STATES = (IDLE, LISTENING, THINKING, SPEAKING, MUTED, GUEST, HOT, UNREADABLE)
READABLE = 0o644
MOST_BYTES = 4096
NAME = re.compile(r"[A-Za-z0-9_.-]{1,64}")
LIBC = ctypes.CDLL(None, use_errno=True)
HERE = -100
EXCHANGE = 2


@dataclass(frozen=True)
class Sign:
    state: str
    by: str


def now() -> str:
    """Returns:
        The time in UTC, such as 2026-01-31T18:00:00Z.
    """
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(path: Path) -> bytes:
    with open(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC), "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise OSError(errno.EINVAL, "is no plain file", str(path))
        return file.read(MOST_BYTES)


def _draft(path: Path, data: bytes) -> Path:
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with open(handle, "wb") as file:
            file.write(data)
            os.fchmod(file.fileno(), READABLE)
    except OSError as error:
        Path(name).unlink()
        raise OSError(error.errno, error.strerror, str(path)) from error
    return Path(name)


def _make(path: Path) -> None:
    try:
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, READABLE))
    except FileExistsError:
        pass


def _swap(one: Path, other: Path) -> None:
    if LIBC.renameat2(HERE, os.fsencode(one), HERE, os.fsencode(other), EXCHANGE):
        number = ctypes.get_errno()
        raise OSError(number, os.strerror(number), str(other))


def _sign(path: Path) -> Sign:
    try:
        data = json.loads(_read(path))
        return Sign(str(data["state"]), str(data["by"]) if "by" in data else "")
    except FileNotFoundError:
        return Sign("", "")
    except (OSError, ValueError, KeyError, TypeError):
        return Sign(UNREADABLE, "")


def _settle(path: Path) -> None:
    handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


class Board:
    def __init__(self, run_dir: Path, clock: Callable[[], str]) -> None:
        """Args:
            run_dir: folder of the state file every topic reads.
            clock: answers the time in UTC.
        """
        self.path = run_dir / "state.json"
        self.clock = clock

    def read(self) -> Sign:
        """Returns:
            The state and who wrote it: both empty when nobody did, and unreadable when the file is there but tells nothing.
        """
        return _sign(self.path)

    def guest(self) -> bool:
        """Returns:
            True while another service says that a guest wants neither picture nor sound taken; also when nobody can tell.
        """
        return self.read().state in (GUEST, UNREADABLE)

    def try_write(self) -> None:
        """Raises:
            OSError: a new state could not be written now.
        """
        _draft(self.path, bytes(MOST_BYTES)).unlink()

    def mend(self) -> None:
        """Raises:
            OSError: a state file that tells nothing cannot be removed.
        """
        if self.read().state == UNREADABLE:
            self.path.unlink(missing_ok=True)

    def put(self, state: str) -> None:
        """Args:
            state: the new state; guest of another service stays, a file nobody can read too, and hot stays while he is only idle.

        Raises:
            OSError: the folder cannot be written.
        """
        shown = self.read()
        if shown.state in (state, GUEST, UNREADABLE) or (shown.state == HOT and state == IDLE):
            return
        fresh = _draft(self.path, (json.dumps({"state": state, "since": self.clock(), "by": BY}) + "\n").encode())
        try:
            os.link(fresh, self.path)
        except FileExistsError:
            # Exception: another service may write guest at any moment. A swap hands out what was there last, so that sign is never lost.
            _swap(fresh, self.path)
            if _sign(fresh).state in (GUEST, UNREADABLE):
                _swap(fresh, self.path)
        finally:
            fresh.unlink(missing_ok=True)


class Mute:
    def __init__(self, board: Board, keep_dir: Path) -> None:
        """Args:
            board: the state file; the mute file every topic obeys lies next to it, and a restart empties that folder.
            keep_dir: folder of the copy that survives a restart.
        """
        self.board = board
        self.file = board.path.with_name("mute")
        self.kept = keep_dir / "mute"
        self.fault = ""

    def on(self) -> bool:
        """Returns:
            True while nobody may record; also when nobody can tell.
        """
        try:
            self.file.lstat()
        except FileNotFoundError:
            return False
        except OSError:
            return True
        return True

    def close(self) -> None:
        """Raises:
            OSError: the mute file cannot be written.
        """
        _make(self.file)
        self.follow()

    def open(self) -> bool:
        """Returns:
            True when he may hear again, False while guest mode or another service keeps him deaf, also when nobody can tell.

        Raises:
            OSError: a file cannot be removed.
        """
        if self.board.guest() or not self._of_a_person():
            return False
        self.kept.unlink(missing_ok=True)
        self.file.unlink(missing_ok=True)
        return True

    def toggle(self) -> bool:
        """Returns:
            False when guest mode or another service keeps him deaf.

        Raises:
            OSError: a file cannot be written.
        """
        if self.on():
            return self.open()
        self.close()
        return True

    def restore(self) -> None:
        """Raises:
            OSError: the mute file cannot be written.
        """
        if os.path.lexists(self.kept):
            _make(self.file)

    def follow(self) -> None:
        try:
            if not self.on():
                self.kept.unlink(missing_ok=True)
            elif self._of_a_person() and not os.path.lexists(self.kept):
                self._keep()
            self.fault = ""
        except OSError as error:
            self.fault = f"mute will not survive a restart, because {self.kept} cannot be changed: {error.strerror}"

    def _keep(self) -> None:
        _make(self.kept)
        try:
            for path in (self.kept, self.kept.parent):
                _settle(path)
        except OSError:
            self.kept.unlink()
            raise

    def _of_a_person(self) -> bool:
        try:
            return not _read(self.file).strip()
        except FileNotFoundError:
            return True
        except OSError:
            return False
