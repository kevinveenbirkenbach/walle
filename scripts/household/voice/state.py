from __future__ import annotations

import contextlib
import ctypes
import errno
import json
import os
import re
import stat
import struct
import tempfile
import threading
import time
import weakref
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

BY = "voice"
GUARD = "mute-guard"
IDLE, LISTENING, THINKING, SPEAKING, MUTED = "idle", "listening", "thinking", "speaking", "muted"
GUEST, HOT, UNREADABLE, CLOSED = "guest", "hot", "unreadable", "closed"
STATES = (IDLE, LISTENING, THINKING, SPEAKING, MUTED, GUEST, HOT, UNREADABLE, CLOSED)
READABLE = 0o644
MOST_BYTES = 4096
NAME = re.compile(r"[A-Za-z0-9_.-]{1,64}")
LIBC = ctypes.CDLL(None, use_errno=True)
HERE = -100
NOBODY_THERE, EXCHANGE = 1, 2
CAME = 0x80 | 0x100
EVENT = struct.Struct("iIII")
MOST_EVENTS = 65536
NOBODY, PERSON, OTHER = "", "person", "other"
SETTLED_SECONDS = 1.0
LOOK_SECONDS = 0.05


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


def _worked(answer: int, path: Path) -> int:
    if answer < 0:
        number = ctypes.get_errno()
        raise OSError(number, os.strerror(number), str(path))
    return answer


def _move(one: Path, other: Path, how: int) -> None:
    _worked(LIBC.renameat2(HERE, os.fsencode(one), HERE, os.fsencode(other), how), other)


def _put_back(aside: Path, path: Path) -> None:
    try:
        _move(aside, path, NOBODY_THERE)
    except FileExistsError:
        aside.unlink()


def _there(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


def _inode(path: Path) -> int:
    try:
        return path.lstat().st_ino
    except OSError:
        return 0


def _age(path: Path) -> float:
    try:
        return time.time() - path.lstat().st_mtime
    except OSError:
        return SETTLED_SECONDS


def _open_to_all(path: Path) -> None:
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError:
        return
    try:
        if stat.S_ISREG(os.fstat(handle).st_mode):
            with contextlib.suppress(PermissionError):
                os.fchmod(handle, READABLE)
    finally:
        os.close(handle)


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
    by = BY

    def __init__(self, run_dir: Path, clock: Callable[[], str]) -> None:
        """Args:
            run_dir: folder of the state file every topic reads.
            clock: answers the time in UTC.
        """
        self.path = run_dir / "state.json"
        self.aside = run_dir / ".state.json.aside"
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
        _open_to_all(self.path)
        if self.read().state != UNREADABLE:
            return
        self._exchange(self._line(MUTED), (GUEST,))

    def recover(self) -> None:
        """Raises:
            OSError: a guest sign that a crash left next to the state file cannot be put back.
        """
        if not _there(self.aside):
            return
        if _sign(self.aside).state not in (GUEST, UNREADABLE) or self.read().by not in (BY, GUARD, ""):
            self.aside.unlink()
        elif _there(self.path):
            self._give_back(self.path.lstat().st_ino)
        else:
            _put_back(self.aside, self.path)

    def _give_back(self, placed: int) -> None:
        while self.aside.lstat().st_ino != placed:
            back = self.aside.lstat().st_ino
            _move(self.aside, self.path, EXCHANGE)
            if self.aside.lstat().st_ino == placed:
                break
            placed = back
        self.aside.unlink()

    def put(self, state: str, again: bool) -> bool:
        """Args:
            state: the new state; guest of another service stays, a file nobody can read too, and hot stays while he is only idle.
            again: True writes it with a new time although it is shown already.

        Returns:
            True when it was written.

        Raises:
            OSError: the folder cannot be written.
        """
        self.recover()
        shown = self.read()
        stays = (GUEST, UNREADABLE, HOT) if state == IDLE else (GUEST, UNREADABLE)
        if shown.state in stays or (shown == Sign(state, self.by) and not again):
            return False
        fresh = self._line(state)
        try:
            os.link(fresh, self.path)
        except FileExistsError:
            self._exchange(fresh, stays)
        finally:
            fresh.unlink(missing_ok=True)
        return True

    def words(self, state: str) -> dict[str, str]:
        """Args:
            state: the new state.

        Returns:
            What the state file shall say.
        """
        return {"state": state, "since": self.clock(), "by": self.by}

    def _line(self, state: str) -> Path:
        return _draft(self.path, (json.dumps(self.words(state)) + "\n").encode())

    def _exchange(self, fresh: Path, stays: tuple[str, ...]) -> None:
        os.rename(fresh, self.aside)
        placed = self.aside.lstat().st_ino
        _move(self.aside, self.path, EXCHANGE)
        if _sign(self.aside).state in stays:
            self._give_back(placed)
        else:
            self.aside.unlink()


class Arrivals:
    def __init__(self, folder: Path) -> None:
        """Args:
            folder: where a file may come and go again between two looks.

        Raises:
            OSError: the kernel does not watch the folder.
        """
        self.handle = _worked(LIBC.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC), folder)
        weakref.finalize(self, os.close, self.handle)
        _worked(LIBC.inotify_add_watch(self.handle, os.fsencode(folder), CAME), folder)

    def names(self) -> set[str]:
        """Returns:
            Every file that came since the last call, also one that is gone again.

        Raises:
            OSError: the kernel does not tell.
        """
        try:
            events = os.read(self.handle, MOST_EVENTS)
        except BlockingIOError:
            return set()
        found = set()
        while events:
            end = EVENT.size + EVENT.unpack_from(events)[-1]
            found.add(os.fsdecode(events[EVENT.size : end].rstrip(b"\0")))
            events = events[end:]
        return found


class Mute:
    def __init__(self, board: Board, keep_dir: Path) -> None:
        """Args:
            board: the state file; the mute file every topic obeys lies next to it, and a restart empties that folder.
            keep_dir: folder of the copy that survives a restart; it holds only what a person wished.
        """
        self.board = board
        self.file = board.path.with_name("mute")
        self.leaving = board.path.with_name(".mute.leaving")
        self.kept = keep_dir / "mute"
        self.fault = ""
        self.wish = False
        self.holding = False
        self.copied = False
        self.seen = NOBODY
        self.settling = (0, 0.0)
        self.arrivals: Arrivals | None = None
        self.lock = threading.RLock()

    def on(self) -> bool:
        """Returns:
            True while nobody may record; also when nobody can tell.
        """
        if self.holding or self.wish or any(_there(path) for path in (self.file, self.leaving, self.file)):
            return True
        return self.seen != PERSON and _there(self.kept)

    def bars(self) -> bool:
        """Returns:
            True while he may neither record nor send what he recorded, for a mute or for a guest.
        """
        return self.on() or self.board.guest()

    def hold(self) -> None:
        self.holding = True

    def settle(self) -> None:
        with self.lock:
            if not self.board.guest():
                self.close()
            self.holding = False

    def close(self) -> bool:
        """Returns:
            True when every service can see it and it outlives the mute of a service; else fault says why, and this process stays deaf until it worked.
        """
        with self.lock:
            self.wish, self.copied = True, False
            self.fault = self._trouble(self._keep)
            self._share()
            return not self.wish

    def _share(self) -> None:
        lost = self._trouble(lambda: _make(self.file))
        self.fault = lost if lost else self.fault
        self.wish = bool(lost) or (self._owner() == OTHER and not self.copied)

    def open(self) -> bool:
        """Returns:
            True when he may hear again, False while guest mode or another service keeps him deaf, also when nobody can tell.

        Raises:
            OSError: a file cannot be removed.
        """
        with self.lock:
            if self.board.guest() or not self._judge() or self._owner() == OTHER:
                return False
            self.kept.unlink(missing_ok=True)
            self.wish = False
            return self._remove() and self._owner() == NOBODY

    def _remove(self) -> bool:
        try:
            os.rename(self.file, self.leaving)
        except FileNotFoundError:
            return True
        return self._judge()

    def _judge(self) -> bool:
        if not _there(self.leaving):
            return True
        if self._stays_a_persons(self.leaving):
            self.leaving.unlink(missing_ok=True)
            return True
        _put_back(self.leaving, self.file)
        return False

    def _stays_a_persons(self, path: Path) -> bool:
        end = time.monotonic() + SETTLED_SECONDS
        while _of_a_person(path) and time.monotonic() < end and 0 <= _age(path) < SETTLED_SECONDS:
            time.sleep(LOOK_SECONDS)
        return _of_a_person(path)

    def toggle(self) -> bool:
        """Returns:
            False when guest mode or another service keeps him deaf; then he stays deaf after it too, until somebody opens him.

        Raises:
            OSError: a file cannot be removed.
        """
        with self.lock:
            foreign = self.board.guest() or self._owner() == OTHER
            if self.on() and not foreign:
                return self.open()
            self.close()
            return not foreign

    def restore(self) -> None:
        if _there(self.kept):
            self.close()

    def follow(self) -> None:
        with self.lock:
            before = OTHER if self._came() else self.seen
            self.seen = owner = self._owner()
            if self.wish and self.copied:
                self._share_again()
            elif self.wish or self._outlives(owner, before):
                self.close()
            elif owner == NOBODY:
                self.fault = self._trouble(lambda: self.kept.unlink(missing_ok=True))
            elif owner == PERSON and self._settled() and not _there(self.kept):
                self.fault = self._trouble(self._keep)

    def _came(self) -> bool:
        try:
            if self.arrivals is None:
                self.arrivals = Arrivals(self.file.parent)
            return self.file.name in self.arrivals.names()
        except OSError:
            return True

    def _share_again(self) -> None:
        self.wish = _there(self.kept)
        if self.wish:
            self._share()

    def _outlives(self, owner: str, before: str) -> bool:
        return owner == NOBODY and (before != PERSON or self._came()) and _there(self.kept)

    def _settled(self) -> bool:
        number = _inode(self.file)
        if number != self.settling[0]:
            self.settling = (number, time.monotonic())
        return time.monotonic() - self.settling[1] >= SETTLED_SECONDS

    def _trouble(self, attempt: Callable[[], None]) -> str:
        try:
            attempt()
        except OSError as error:
            what = "mute will not survive a restart" if str(error.filename).startswith(str(self.kept.parent)) else "no other service knows that he is muted"
            return f"{what}, because {error.filename} cannot be changed: {error.strerror}"
        return ""

    def _keep(self) -> None:
        new = not _there(self.kept)
        _make(self.kept)
        self.copied = True
        try:
            for path in (self.kept, self.kept.parent) if new else ():
                _settle(path)
        except FileNotFoundError:
            return
        except OSError as error:
            self.kept.unlink(missing_ok=True)
            self.copied = False
            raise OSError(error.errno, error.strerror, str(self.kept)) from error

    def _owner(self) -> str:
        owner = _owner_of(self.file)
        return _owner_of(self.leaving) if owner == NOBODY else owner


def _owner_of(path: Path) -> str:
    try:
        found = path.lstat()
        return PERSON if stat.S_ISREG(found.st_mode) and (not found.st_size or not _read(path).strip()) else OTHER
    except FileNotFoundError:
        return NOBODY
    except OSError:
        return OTHER


def _of_a_person(path: Path) -> bool:
    return _owner_of(path) != OTHER
