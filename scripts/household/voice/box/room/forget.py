from __future__ import annotations

import re
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing
from datetime import datetime
from pathlib import Path

PROFILE = "room"
PARTS = ("", "state.db", "sessions", "logs")
AGES = "SELECT id, coalesce(last_activity_at, started_at) FROM sessions"
DAY = 86400.0
COMMAND_SECONDS = 300
PLAIN_ID = re.compile(r"\w[\w.:-]*")
STAMP = re.compile(rb"\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d")


def _hermes(*words: str) -> bool:
    command = ["hermes", "-p", PROFILE, "sessions", *words]
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=COMMAND_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        return False
    return done.returncode == 0


def _stored(store: Path, now: float) -> dict[str, float]:
    with closing(sqlite3.connect(f"{store.as_uri()}?mode=ro", uri=True)) as base:
        rows = base.execute(AGES).fetchall()
    ages = {str(name): now - float(when) for name, when in rows}
    if any(age < -DAY for age in ages.values()):
        raise ValueError("a session lies in the future, so its age is unknown")
    return ages


def _emptied(store: Path) -> bool:
    with closing(sqlite3.connect(store)) as base:
        return base.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0


def _sessions(folder: Path, now: float) -> str:
    store = folder / "state.db"
    if not store.exists():
        return ""
    for name, age in _stored(store, now).items():
        if age > DAY and PLAIN_ID.fullmatch(name):
            _hermes("delete", "--yes", name)
    packed = _hermes("optimize")
    emptied = _emptied(store)
    late = sum(age > 2 * DAY for age in _stored(store, now).values())
    if late:
        return f"{late} questions are older than two days and still there"
    if not packed:
        return "hermes sessions optimize failed, so the file may still hold deleted questions"
    return "" if emptied else "somebody reads the store all the time, so state.db-wal may still hold deleted questions"


def _requests(folder: Path, now: float) -> str:
    for path in (folder / "sessions").glob("request_dump_*"):
        if now - path.lstat().st_mtime > DAY:
            path.unlink()
    return ""


def _fresh(lines: Iterable[bytes], now: float) -> Iterator[bytes]:
    fresh = False
    for line in lines:
        stamp = STAMP.match(line)
        if stamp:
            fresh = abs(now - datetime.fromisoformat(stamp[0].decode()).timestamp()) <= DAY
        if fresh:
            yield line


def _logs(folder: Path, now: float) -> str:
    for path in (folder / "logs").glob("*.log*"):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("r+b") as file:
            lines = file.readlines()
            kept = list(_fresh(lines, now))
            if len(kept) < len(lines):
                file.seek(0)
                file.writelines(kept)
                file.truncate()
    return ""


STEPS: dict[str, Callable[[Path, float], str]] = {"sessions": _sessions, "old requests": _requests, "logs": _logs}


def forget(data: Path, now: float) -> list[str]:
    """Args:
        data: the folder of Hermes; only its profile for the room is touched.
        now: seconds since 1970.

    Returns:
        What is wrong, one text each, never with words of a question; empty when no question is older than two days.
    """
    folder, real = data / "profiles" / PROFILE, data.resolve() / "profiles" / PROFILE
    if not folder.is_dir():
        return [f"{folder} is missing, so nothing was deleted"]
    if any((folder / part).resolve() != real / part for part in PARTS):
        return [f"{folder} holds a link to another place, so nothing was deleted"]
    problems = []
    for name, step in STEPS.items():
        try:
            problem = step(folder, now)
        except (OSError, sqlite3.Error, ValueError, TypeError) as error:
            problem = f"{type(error).__name__}: {error}"
        if problem:
            problems.append(f"{name}: {problem}")
    return problems


def waiting(data: Path, now: float) -> int:
    """Args:
        data: the folder of Hermes, after the deletion.
        now: seconds since 1970.

    Returns:
        How many questions are older than a day, because Hermes could not delete them yet.
    """
    store = data / "profiles" / PROFILE / "state.db"
    return sum(age > DAY for age in _stored(store, now).values()) if store.exists() else 0


def main(argv: list[str]) -> int:
    """Args:
        argv: the folder of Hermes.

    Returns:
        0 when no question of the room is older than two days, else 1.
    """
    data, now = Path(argv[0]), time.time()
    problems = forget(data, now)
    for problem in problems:
        sys.stderr.write(f"FAIL: {problem}\n")
    if problems:
        return 1
    if left := waiting(data, now):
        sys.stderr.write(f"WAIT: {left} questions are older than a day and Hermes could not delete them, the next night tries again\n")
    sys.stdout.write("OK: no spoken question is older than two days\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
