from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

BY = "voice"
IDLE, LISTENING, THINKING, SPEAKING, MUTED = "idle", "listening", "thinking", "speaking", "muted"
GUEST, HOT = "guest", "hot"
READABLE = 0o644
OWNER_BYTES = 200


@dataclass(frozen=True)
class Sign:
    state: str
    by: str


def now() -> str:
    """Returns:
        The time in UTC, such as 2026-01-31T18:00:00Z.
    """
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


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
            The state and who wrote it, both empty when nobody did.
        """
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return Sign(str(data["state"]), str(data["by"]))
        except (OSError, ValueError, KeyError, TypeError):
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
        fresh = self.path.with_name(f".state.{os.getpid()}")
        fresh.write_text(json.dumps({"state": state, "since": self.clock(), "by": BY}) + "\n", encoding="utf-8")
        fresh.chmod(READABLE)
        fresh.replace(self.path)


def _keep(path: Path, owner: bytes) -> None:
    with path.open("wb") as file:
        file.write(owner)
        os.fsync(file.fileno())
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


class Mute:
    def __init__(self, board: Board, keep_dir: Path) -> None:
        """Args:
            board: the state file; the mute file every topic obeys lies next to it, and a restart empties that folder.
            keep_dir: folder of the copy that survives a restart.
        """
        self.board = board
        self.file = board.path.with_name("mute")
        self.kept = keep_dir / "mute"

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
            OSError: a file cannot be written.
        """
        self.file.touch()
        self.follow()

    def open(self) -> bool:
        """Returns:
            True when he may hear again, False while a guest wants nobody to record; only who set guest ends it.

        Raises:
            OSError: a file cannot be written.
        """
        if self.board.guest():
            return False
        self.kept.unlink(missing_ok=True)
        self.file.unlink(missing_ok=True)
        return True

    def restore(self) -> None:
        """Raises:
            OSError: a file cannot be written.
        """
        if self.kept.exists() and not self.on():
            self.file.write_bytes(self.kept.read_bytes())

    def follow(self) -> None:
        """Raises:
            OSError: a file cannot be written.
        """
        try:
            owner = self.file.read_bytes()[:OWNER_BYTES]
        except FileNotFoundError:
            self.kept.unlink(missing_ok=True)
            return
        except PermissionError:
            owner = b""
        if not self.kept.exists():
            _keep(self.kept, owner)
