from __future__ import annotations

import tomllib
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, get_origin, get_type_hints
from zoneinfo import ZoneInfo

NONE = "none"
SHORTEST_DARK = 10
ENGINES = ("piper", "gateway")
QUIET_MODES = ("soft", "text")
THING = "{thing}"


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Sound:
    microphone: str
    speaker: str
    lost: str
    unsure: str


@dataclass(frozen=True)
class Wake:
    keywords: str
    model_dir: str
    speech_model: str


@dataclass(frozen=True)
class Listen:
    silence_seconds: float
    wait_seconds: float
    question_seconds: float


@dataclass(frozen=True)
class Speech:
    url: str
    header_file: str
    hear_model: str
    speak_model: str
    timeout_seconds: float
    containers: tuple[str, ...]
    cloud: bool


@dataclass(frozen=True)
class Agent:
    url: str
    header_file: str
    tools: tuple[str, ...]
    timeout_seconds: float


@dataclass(frozen=True)
class Language:
    allowed: tuple[str, ...]
    fallback: str


@dataclass(frozen=True)
class Voice:
    engine: str
    model: str
    sorry: str
    guests: str
    alone: str
    noted: str
    unsure: str
    long: str
    failed: str


@dataclass(frozen=True)
class Orders:
    socket: str
    guests: tuple[str, ...]
    shopping: tuple[str, ...]
    around: tuple[str, ...]
    never: tuple[str, ...]


@dataclass(frozen=True)
class Quiet:
    start: str
    end: str
    timezone: str
    mode: str
    volume: float


@dataclass(frozen=True)
class Panel:
    chip: str
    button: int
    light: int


@dataclass(frozen=True)
class Screen:
    command: tuple[str, ...]
    seen: tuple[str, ...]
    dark_seconds: float


@dataclass(frozen=True)
class Config:
    sound: Sound
    wake: Wake
    listen: Listen
    speech: Speech
    agent: Agent
    language: Language
    voice: dict[str, Voice]
    orders: Orders
    quiet: Quiet
    panel: Panel
    screen: Screen


def _texts(where: str, value: Any) -> tuple[str, ...]:
    if isinstance(value, list) and all(isinstance(item, str) and item for item in value):
        return tuple(value)
    raise ConfigError(f"{where} must be a list of texts")


def _number(where: str, value: float) -> float:
    if value < 0:
        raise ConfigError(f"{where} must not be negative")
    return float(value)


def _value(where: str, kind: Any, value: Any) -> Any:
    if get_origin(kind) is tuple:
        return _texts(where, value)
    if kind is float and type(value) in (int, float):
        return _number(where, value)
    if type(value) is not kind:
        raise ConfigError(f"{where} must be {kind.__name__}")
    if value == "":
        raise ConfigError(f"{where} is empty")
    return value


def _table(where: str, kind: type, data: Any) -> Any:
    if not isinstance(data, dict):
        raise ConfigError(f"the table [{where}] is missing")
    hints = get_type_hints(kind)
    names = [field.name for field in fields(kind)]
    unknown = sorted(set(data) - set(names))
    if unknown:
        raise ConfigError(f"{where}.{unknown[0]} is no known setting")
    missing = [name for name in names if name not in data]
    if missing:
        raise ConfigError(f"{where}.{missing[0]} is missing")
    return kind(**{name: _value(f"{where}.{name}", hints[name], data[name]) for name in names})


def _voices(data: Any) -> dict[str, Voice]:
    if not isinstance(data, dict) or not data:
        raise ConfigError("the tables [voice.<language>] are missing")
    return {language: _table(f"voice.{language}", Voice, table) for language, table in data.items()}


def clock(where: str, text: str) -> int:
    """Args:
        where: name of the setting, for the error.
        text: time of day such as 22:30.

    Returns:
        Minutes since midnight.

    Raises:
        ConfigError: the text is no time of day.
    """
    hours, colon, minutes = text.partition(":")
    if colon and hours.isdecimal() and minutes.isdecimal() and int(hours) < 24 and int(minutes) < 60:
        return int(hours) * 60 + int(minutes)
    raise ConfigError(f"{where} must be a time such as 22:30, not {text}")


def _choice(where: str, value: str, choices: tuple[str, ...]) -> None:
    if value not in choices:
        raise ConfigError(f"{where} must be one of {', '.join(choices)}, not {value}")


def _check_signs(panel: Panel, screen: Screen) -> None:
    if panel.chip == NONE and (panel.button >= 0 or panel.light >= 0):
        raise ConfigError("panel.chip is none, but panel.button or panel.light names a line")
    if panel.chip != NONE and panel.button < 0 and panel.light < 0:
        raise ConfigError("panel.chip names a chip, but neither panel.button nor panel.light names a line")
    if panel.light < 0 and not screen.seen:
        raise ConfigError("neither panel.light nor screen.seen is set, so nobody would see when he hears")
    if screen.dark_seconds < SHORTEST_DARK:
        raise ConfigError(f"screen.dark_seconds must be at least {SHORTEST_DARK}")


def _check_orders(orders: Orders, voices: dict[str, Voice]) -> None:
    for sentence in orders.shopping:
        if sentence.count(THING) != 1 or sentence.strip() == THING:
            raise ConfigError(f"orders.shopping needs {THING} once in every sentence and fixed words next to it, unlike {sentence}")
    for language, voice in voices.items():
        if THING not in voice.noted:
            raise ConfigError(f"voice.{language}.noted needs {THING}, so that everybody hears what he wrote down")


def _check(config: Config) -> None:
    _check_signs(config.panel, config.screen)
    _check_orders(config.orders, config.voice)
    if config.language.fallback not in config.language.allowed:
        raise ConfigError("language.fallback is not in language.allowed")
    for language in config.language.allowed:
        if language not in config.voice:
            raise ConfigError(f"voice.{language} is missing, but language.allowed names {language}")
    for language, voice in config.voice.items():
        _choice(f"voice.{language}.engine", voice.engine, ENGINES)
    _choice("quiet.mode", config.quiet.mode, QUIET_MODES)
    if config.quiet.mode == "text" and not config.screen.command:
        raise ConfigError("quiet.mode is text, but screen.command is empty, so nobody would see an answer")
    if config.quiet.volume > 1:
        raise ConfigError("quiet.volume must be between 0 and 1")
    clock("quiet.start", config.quiet.start)
    clock("quiet.end", config.quiet.end)
    try:
        ZoneInfo(config.quiet.timezone)
    except (KeyError, ValueError, OSError) as error:
        raise ConfigError(f"quiet.timezone {config.quiet.timezone} is no known time zone") from error


def load(path: Path) -> Config:
    """Args:
        path: the TOML file with every setting of the voice service.

    Returns:
        The checked settings.

    Raises:
        ConfigError: the file cannot be read, or a setting is missing, unknown or wrong; the error names it.
    """
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ConfigError(f"{path} cannot be read: {error.strerror}") from error
    except ValueError as error:
        raise ConfigError(f"{path} is no valid TOML: {error}") from error
    names = [field.name for field in fields(Config)]
    unknown = sorted(set(data) - set(names))
    if unknown:
        raise ConfigError(f"{path}: [{unknown[0]}] is no known table")
    hints = get_type_hints(Config)
    try:
        tables: dict[str, Any] = {name: _voices(data.get(name)) if name == "voice" else _table(name, hints[name], data.get(name)) for name in names}
        config = Config(**tables)
        _check(config)
    except ConfigError as error:
        raise ConfigError(f"{path}: {error}") from error
    return config
