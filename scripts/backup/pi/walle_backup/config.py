from __future__ import annotations

import dataclasses
import fcntl
import json
import os
import tempfile
from pathlib import Path

from .run import Failure

HOME = Path("/etc/walle-backup")
STATE = Path("/var/lib/walle-backup/state.json")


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


def load(path: Path = HOME / "config.json") -> Config:
    """Args:
        path: the settings file make backup-install writes.

    Returns:
        The settings.

    Raises:
        Failure: when the file or one of its values is missing or has the wrong type.
    """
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


def read_state(path: Path = STATE) -> dict:
    """Args:
        path: the file the runs keep their results in.

    Returns:
        What earlier runs noted, empty before the first run.

    Raises:
        Failure: when the file is damaged.
    """
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise Failure(f"{path} is damaged; delete it, the next run writes a new one") from error


def note(changes: dict, path: Path = STATE) -> dict:
    """Args:
        changes: the values to add or replace.
        path: the state file.

    Returns:
        The whole state after the change.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with (path.parent / ".lock").open("w", encoding="ascii") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = {**read_state(path), **changes}
        write_atomic(path, json.dumps(state, indent=2, sort_keys=True) + "\n")
    return state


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
