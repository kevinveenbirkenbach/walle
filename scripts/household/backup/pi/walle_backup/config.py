from __future__ import annotations

import dataclasses
import datetime
import fcntl
import json
import os
import tempfile
from pathlib import Path

from .run import Failure

HOME = Path("/etc/walle-backup")
STATE = Path("/var/lib/walle-backup/state.json")
ASIDE = "state.damaged.json"
MOMENTS = ("installed", "newest", "testing", "cut", "reset", "unsearched")
FIRST = {
    "installed": "",
    "newest": "",
    "night": {"at": "", "ok": True, "why": "no run took place"},
    "second": {"newest": "", "reached": "", "damaged": [], "why": ""},
    "trial": {"at": "", "passed": "", "ok": True, "why": "", "counts": {}},
    "deletions": {"why": ""},
    "unsent": False,
    "testing": "",
    "many": "",
    "lost": [],
    "months": [],
    "unsearched": "",
    "worn": {"at": "", "files": 0, "copies": 0},
    "replacing": "",
    "silent": "",
    "cut": "",
    "stuck": "",
    "reset": "",
    "told": {},
}


@dataclasses.dataclass(frozen=True)
class Config:
    box: str
    project: str
    folder: str
    agent_data: str
    database_container: str
    keep_daily: int
    keep_weekly: int
    keep_monthly: int
    second: str
    second_port: int
    news: str
    news_server: str
    news_to: str


def load() -> Config:
    """Returns:
        The settings.

    Raises:
        Failure: when the file or one of its values is missing or has the wrong type.
    """
    path = HOME / "config.json"
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise Failure(f"{path} is missing; run make backup-install") from error
    except ValueError as error:
        raise Failure(f"{path} is no valid JSON; run make backup-install") from error
    for field in dataclasses.fields(Config):
        if field.name not in values:
            raise Failure(f"{path} holds no value {field.name}; run make backup-install")
        kind = int if field.type == "int" else str
        if not isinstance(values[field.name], kind) or values[field.name] == "":
            raise Failure(f"{path}: {field.name} is empty or no {kind.__name__}")
    return Config(**{field.name: values[field.name] for field in dataclasses.fields(Config)})


def read_state() -> dict:
    """Returns:
        What earlier runs noted, with the starting value of everything they did not note yet.

    Raises:
        Failure: when the file is damaged.
    """
    if not STATE.exists():
        return dict(FIRST)
    try:
        stored = json.loads(STATE.read_text(encoding="utf-8"))
        return {key: fitted(first, stored.get(key)) for key, first in FIRST.items()}
    except (ValueError, AttributeError) as error:
        raise Failure(f"{STATE} is damaged; the next run starts a new one") from error


def heal(now: str) -> None:
    """Args:
        now: the present moment. A state file that is lost or damaged starts over with it, and the news tell that.
            The damaged one stays beside the new one.
    """
    try:
        state = read_state()
        inner = (state["second"]["newest"], state["second"]["reached"], state["trial"]["passed"], state["worn"]["at"])
        for moment in filter(None, (*(state[name] for name in MOMENTS), *inner, *state["told"].values())):
            datetime.datetime.fromisoformat(moment)
        if state["installed"]:
            return
    except (Failure, OSError, ValueError, TypeError):
        os.replace(STATE, STATE.with_name(ASIDE))
    note({"installed": now, "reset": now})


def fitted(first: object, value: object) -> object:
    """Args:
        first: what a new state file holds.
        value: what the file of an older version holds in that place.

    Returns:
        The value with everything that was added since, or the first one when its kind has changed.
    """
    if not isinstance(value, type(first)):
        return first
    return {**first, **value} if isinstance(first, dict) else value


def note(changes: dict) -> None:
    """Args:
        changes: the values to replace in the state file.
    """
    STATE.parent.mkdir(parents=True, exist_ok=True)
    with (STATE.parent / ".lock").open("w", encoding="ascii") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        write_atomic(STATE, json.dumps({**read_state(), **changes}, indent=2, sort_keys=True) + "\n")


def write_atomic(path: Path, text: str) -> None:
    """Args:
        path: the file to replace, readable by root only.
        text: its new content.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())
    os.replace(temporary, path)
