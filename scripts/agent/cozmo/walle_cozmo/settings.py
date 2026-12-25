from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

CLOCK = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")


class SettingsError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    robot_host: str
    robot_port: int
    state_file: Path
    mute_file: Path
    quiet_from: time
    quiet_to: time
    timezone: ZoneInfo
    speech_url: str
    speech_model: str
    speech_voice: str
    callers: tuple[str, ...]


def clock(value: object) -> time:
    """Args:
        value: a time of day such as 21:30.

    Returns:
        The time of day.

    Raises:
        SettingsError: the value is no time of day.
    """
    if not isinstance(value, str) or not CLOCK.fullmatch(value):
        raise SettingsError(f"{value!r} is no time of day such as 21:30")
    return time.fromisoformat(value)


def _zone(value: object) -> ZoneInfo:
    try:
        return ZoneInfo(_text(value))
    except (ZoneInfoNotFoundError, ValueError, OSError) as error:
        raise SettingsError(f"{value!r} is no known time zone such as Europe/Berlin") from error


def _text(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise SettingsError(f"{value!r} is no text")
    return value


def _path(value: object) -> Path:
    path = Path(_text(value))
    if not path.is_absolute():
        raise SettingsError(f"{value!r} is no absolute path")
    return path


def port(value: object) -> int:
    if type(value) is not int or not 0 < value < 65536:
        raise SettingsError(f"{value!r} is no port number")
    return value


def _names(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise SettingsError(f"{value!r} is no list of user names")
    return tuple(_text(name) for name in value)


READERS = {
    "robot_host": _text,
    "robot_port": port,
    "state_file": _path,
    "mute_file": _path,
    "quiet_from": clock,
    "quiet_to": clock,
    "timezone": _zone,
    "speech_url": _text,
    "speech_model": _text,
    "speech_voice": _text,
    "callers": _names,
}


def check(data: object, source: str, readers: dict[str, Callable[[object], object]]) -> dict[str, object]:
    """Args:
        data: the loaded settings.
        source: where they come from, for the error text.
        readers: what reads each value; the settings hold these names and no other.

    Returns:
        The checked values.

    Raises:
        SettingsError: a key is missing, unknown or has a wrong value; the text names it.
    """
    if not isinstance(data, dict):
        raise SettingsError(f"{source} holds no settings")
    for name in sorted(readers.keys() - data.keys()):
        raise SettingsError(f"{source}: {name} is missing")
    for name in sorted(data.keys() - readers.keys()):
        raise SettingsError(f"{source}: {name} is unknown")
    values = {}
    for name, read in readers.items():
        try:
            values[name] = read(data[name])
        except SettingsError as error:
            raise SettingsError(f"{source}: {name}: {error}") from error
    return values


def parse(data: object, source: str) -> Settings:
    """Args:
        data: the loaded settings.
        source: where they come from, for the error text.

    Returns:
        The checked settings.

    Raises:
        SettingsError: a key is missing, unknown or has a wrong value; the text names it.
    """
    values = check(data, source, READERS)
    if values["quiet_from"] == values["quiet_to"]:
        raise SettingsError(f"{source}: quiet_from and quiet_to must differ")
    return Settings(**values)


def read_file(path: Path) -> object:
    """Args:
        path: a file of settings.

    Returns:
        What it holds.

    Raises:
        SettingsError: the file is missing or no JSON; the text names it.
    """
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise SettingsError(f"{path} cannot be read: {error.strerror}") from error
    except ValueError as error:
        raise SettingsError(f"{path} is no JSON: {error}") from error


def load(path: Path) -> Settings:
    """Args:
        path: the settings file.

    Returns:
        The checked settings.

    Raises:
        SettingsError: the file is missing or wrong; the text names it.
    """
    return parse(read_file(path), str(path))
