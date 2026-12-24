from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

FILE = "/etc/walle/games.env"


class SettingsError(Exception):
    pass


def text(environment: Mapping[str, str], key: str) -> str:
    """Args:
        environment: the process environment.
        key: the name of the setting.

    Returns:
        Its value.

    Raises:
        SettingsError: the setting is missing or empty.
    """
    value = environment.get(key, "")
    if not value:
        raise SettingsError(f"{key} is not set; fill it in in {FILE}")
    return value


def folder(environment: Mapping[str, str], key: str) -> Path:
    """Args:
        environment: the process environment.
        key: the name of the setting that holds a folder.

    Returns:
        The folder.

    Raises:
        SettingsError: the setting is missing, relative or names no folder.
    """
    path = Path(text(environment, key))
    if not path.is_absolute():
        raise SettingsError(f"{key} is '{path}'; write the whole path, starting with /")
    if not path.is_dir():
        raise SettingsError(f"{key}: the folder {path} is missing; is its disk plugged in?")
    return path


def seconds(environment: Mapping[str, str], key: str) -> int:
    """Args:
        environment: the process environment.
        key: the name of the setting that holds a number of seconds.

    Returns:
        The number.

    Raises:
        SettingsError: the setting is missing or no whole number.
    """
    value = text(environment, key)
    if not value.isdigit():
        raise SettingsError(f"{key} is '{value}'; write a whole number of seconds")
    return int(value)


def choice(environment: Mapping[str, str], key: str) -> bool:
    """Args:
        environment: the process environment.
        key: the name of the setting that holds yes or no.

    Returns:
        True for yes, False for no.

    Raises:
        SettingsError: the setting is missing or neither yes nor no.
    """
    value = text(environment, key)
    if value not in ("yes", "no"):
        raise SettingsError(f"{key} is '{value}'; write yes or no")
    return value == "yes"
