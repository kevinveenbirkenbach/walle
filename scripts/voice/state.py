from __future__ import annotations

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
GUEST, HOT = "guest", "hot"
STATES = (IDLE, LISTENING, THINKING, SPEAKING, MUTED, GUEST, HOT)
READABLE = 0o644
SHARED = 0o664
MOST_BYTES = 4096
OWNER = re.compile(rb"[A-Za-z0-9_.-]{1,64}")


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


def _draft(path: Path, data: bytes, mode: int) -> Path:
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    fresh = Path(name)
    try:
        with open(handle, "wb") as file:
            file.write(data)
            os.fchmod(file.fileno(), mode)
    except OSError:
        fresh.unlink()
        raise
    return fresh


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
            The state and who wrote it: both empty when nobody did, guest when the file is there but cannot be read.
        """
        try:
            data = json.loads(_read(self.path))
            return Sign(str(data["state"]), str(data["by"]) if "by" in data else "")
        except FileNotFoundError:
            return Sign("", "")
        except OSError:
            return Sign(GUEST, "")
        except (ValueError, KeyError, TypeError):
            return Sign("", "")

    def guest(self) -> bool:
        """Returns:
            True while another service says that a guest wants neither picture nor sound taken.
        """
        return self.read().state == GUEST

    def put(self, state: str) -> None:
        """Args:
            state: the new state; guest of another service stays, and its hot stays while he is only idle.

        Raises:
            OSError: the folder cannot be written.
        """
        shown = self.read()
        if shown.state in (state, GUEST) or (shown.state == HOT and state == IDLE):
            return
        fresh = _draft(self.path, (json.dumps({"state": state, "since": self.clock(), "by": BY}) + "\n").encode(), READABLE)
        # Another service may write guest while the draft is made, and that sign has to stay.
        if self.guest():
            fresh.unlink()
        else:
            fresh.replace(self.path)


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
        try:
            os.close(os.open(self.file, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, SHARED))
        except FileExistsError:
            pass
        self.follow()

    def open(self) -> bool:
        """Returns:
            True when he may hear again, False while a guest wants nobody to record; only who set guest ends it.

        Raises:
            OSError: a file cannot be removed.
        """
        if self.board.guest():
            return False
        self.kept.unlink(missing_ok=True)
        self.file.unlink(missing_ok=True)
        return True

    def toggle(self) -> bool:
        """Returns:
            False when he stays deaf because of a guest.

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
        if os.path.lexists(self.kept) and not self.on():
            _draft(self.file, self._owner(self.kept), SHARED).replace(self.file)

    def follow(self) -> None:
        try:
            if not self.on():
                self.kept.unlink(missing_ok=True)
            elif not os.path.lexists(self.kept):
                fresh = _draft(self.kept, self._owner(self.file), READABLE)
                _settle(fresh)
                fresh.replace(self.kept)
                _settle(self.kept.parent)
            self.fault = ""
        except OSError as error:
            self.fault = f"mute will not survive a restart, because {self.kept} cannot be changed: {error.strerror}"

    def _owner(self, path: Path) -> bytes:
        try:
            words = _read(path).strip()
        except OSError:
            return b""
        return words if OWNER.fullmatch(words) else b""
