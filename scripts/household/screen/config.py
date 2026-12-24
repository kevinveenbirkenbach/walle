from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

VARIABLE = "WALLE_SCREEN_CONFIG"
EXAMPLE = "scripts/household/screen/box/screen.env.example"
SCHEMES = ("http://", "https://")
HOST = re.compile(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?|[0-9a-f:]+")
PATTERN = re.compile(r"(\*\.)?[a-z0-9]([a-z0-9.-]*[a-z0-9])?")
UNIT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9:_.@\\-]*")
DIGITS = 9
DAY = 86400


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    films_url: str
    games_url: str
    hosts: tuple[str, ...]
    photos_dir: Path
    state_file: Path
    run_dir: Path
    page_dir: Path
    port: int
    browser: str
    browser_flags: tuple[str, ...]
    profile_dir: Path
    connector: str
    cec_device: str
    idle_seconds: int
    card_seconds: int
    alarm_seconds: int
    photo_seconds: int
    reach_seconds: int
    run_units: tuple[str, ...]
    kiosk_unit: str


def _pairs(path: Path) -> dict[str, str]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise ConfigError(f"config file {path} cannot be read ({error.strerror}); copy {EXAMPLE} there and fill it in") from error
    pairs = {}
    for line in lines:
        key, mark, value = line.strip().partition("=")
        if mark and not key.startswith("#"):
            pairs[key.strip()] = value.strip().strip('"')
    return pairs


class _Reader:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.pairs = _pairs(path)

    def text(self, key: str) -> str:
        if key not in self.pairs:
            raise ConfigError(f"{key} is not set in {self.path}; add it as {EXAMPLE} shows")
        return self.pairs[key]

    def filled(self, key: str) -> str:
        value = self.text(key)
        if not value:
            raise ConfigError(f"{key} is empty in {self.path}; give it a value as {EXAMPLE} shows")
        return value

    def number(self, key: str, low: int, high: int) -> int:
        value = self.filled(key)
        plain = value.isascii() and value.isdigit() and len(value) <= DIGITS
        if not plain or not low <= int(value) <= high:
            raise ConfigError(f"{key} in {self.path} is '{value[:DIGITS]}'; set a whole number from {low} to {high}")
        return int(value)

    def address(self, key: str) -> str:
        value = self.filled(key)
        if not _plain(value):
            raise ConfigError(
                f"{key} in {self.path} is no plain web address; set one that starts with http:// or https://, with a plain host name, "
                "and without a user name, a password, a question mark, a hash sign, a semicolon or a percent sign. A sign-in belongs on the page, never in this file"
            )
        return value

    def hosts(self, key: str) -> tuple[str, ...]:
        names = self.words(key)
        for name in names:
            if not PATTERN.fullmatch(name):
                raise ConfigError(f"{key} in {self.path} holds an entry that is no host name; set host names such as media.example or *.example, split by commas, never a whole address")
        return names

    def unit(self, key: str) -> str:
        names = self.units(key)
        if len(names) != 1:
            raise ConfigError(f"{key} in {self.path} must name one systemd unit, as {EXAMPLE} shows")
        return names[0]

    def units(self, key: str) -> tuple[str, ...]:
        names = self.words(key)
        for name in names:
            if not UNIT.fullmatch(name):
                raise ConfigError(f"{key} in {self.path} holds '{name}'; set systemd unit names such as menu.service, split by commas")
        return names

    def words(self, key: str) -> tuple[str, ...]:
        return tuple(word.strip() for word in self.text(key).split(",") if word.strip())


def _plain(value: str) -> bool:
    try:
        parts = urlsplit(value)
        ported = parts.port is None or parts.port > 0
    except ValueError:
        return False
    if not value.startswith(SCHEMES) or not parts.hostname or not HOST.fullmatch(parts.hostname):
        return False
    return ported and "@" not in parts.netloc and not any(sign in value for sign in "?#;%")


def host_of(url: str) -> str:
    """Args:
        url: a web address.

    Returns:
        Its host in small letters, or an empty text when it has none.
    """
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return ""
    return host if host else ""


def load(path: Path) -> Config:
    """Args:
        path: the settings file of the screen.

    Returns:
        Its values, each checked.

    Raises:
        ConfigError: the file or one of its keys is missing or malformed.
    """
    reader = _Reader(path)
    return Config(
        films_url=reader.address("SCREEN_FILMS_URL"),
        games_url=reader.address("SCREEN_GAMES_URL"),
        hosts=reader.hosts("SCREEN_HOSTS"),
        photos_dir=Path(reader.filled("SCREEN_PHOTOS_DIR")),
        state_file=Path(reader.filled("SCREEN_STATE_FILE")),
        run_dir=Path(reader.filled("SCREEN_RUN_DIR")),
        page_dir=Path(reader.filled("SCREEN_PAGE_DIR")),
        port=reader.number("SCREEN_PORT", 1024, 65535),
        browser=reader.filled("SCREEN_BROWSER"),
        browser_flags=reader.words("SCREEN_BROWSER_FLAGS"),
        profile_dir=Path(reader.filled("SCREEN_PROFILE_DIR")),
        connector=reader.filled("SCREEN_CONNECTOR"),
        cec_device=reader.filled("SCREEN_CEC_DEVICE"),
        idle_seconds=reader.number("SCREEN_IDLE_SECONDS", 10, DAY),
        card_seconds=reader.number("SCREEN_CARD_SECONDS", 1, DAY),
        alarm_seconds=reader.number("SCREEN_ALARM_SECONDS", 1, DAY),
        photo_seconds=reader.number("SCREEN_PHOTO_SECONDS", 5, DAY),
        reach_seconds=reader.number("SCREEN_REACH_SECONDS", 1, 60),
        run_units=reader.units("SCREEN_RUN_UNITS"),
        kiosk_unit=reader.unit("SCREEN_KIOSK_UNIT"),
    )


def from_environment(environment: Mapping[str, str]) -> Config:
    """Args:
        environment: the process environment.

    Returns:
        The settings of the file the environment names.

    Raises:
        ConfigError: the variable is not set, or the file is missing or malformed.
    """
    if not environment.get(VARIABLE):
        raise ConfigError(f"{VARIABLE} is not set; export it with the path of the settings file, in the box /etc/walle/screen.env")
    return load(Path(environment[VARIABLE]))
