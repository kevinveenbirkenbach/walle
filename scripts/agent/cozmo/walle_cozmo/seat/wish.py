from __future__ import annotations

import json
from collections.abc import Callable, Collection
from dataclasses import dataclass, fields

from . import actions

MAX_TEXT = 200
PLACES = ("table", "floor")
TOUCHED = 0.02


class WrongMessage(ValueError):
    pass


@dataclass(frozen=True)
class Wish:
    ahead: float
    turn: float
    head: float
    lift: float
    fast: bool

    @property
    def neutral(self) -> bool:
        return max(abs(self.ahead), abs(self.turn), abs(self.head), abs(self.lift)) < TOUCHED

    @property
    def drives(self) -> bool:
        return max(abs(self.ahead), abs(self.turn)) >= TOUCHED


NOTHING = Wish(0.0, 0.0, 0.0, 0.0, False)


@dataclass(frozen=True)
class Message:
    kind: str
    value: object
    seen: int


STOP = Message("stop", True, 0)


def _wish(value: object) -> Wish:
    names = {field.name for field in fields(Wish)}
    if not isinstance(value, dict) or value.keys() != names:
        raise WrongMessage(f"a wish names {', '.join(sorted(names))} and nothing else")
    sticks = {name: _share(value[name]) for name in names - {"fast"}}
    return Wish(**sticks, fast=_yes(value["fast"]))


def _share(value: object) -> float:
    if type(value) not in (int, float) or not -1 <= value <= 1:
        raise WrongMessage("a stick gives a number from -1 to 1")
    return float(value)


def _yes(value: object) -> bool:
    if type(value) is not bool:
        raise WrongMessage("this takes true or false")
    return value


def _one_of(names: Collection[str]) -> Callable[[object], str]:
    def read(value: object) -> str:
        if not isinstance(value, str) or value not in names:
            raise WrongMessage(f"this takes one of {', '.join(names)}")
        return value

    return read


def _text(value: object) -> str:
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise WrongMessage(f"Cozmo says a text of at most {MAX_TEXT} characters")
    line = " ".join("".join(sign if sign.isprintable() else " " for sign in value).split())
    if not line:
        raise WrongMessage("Cozmo needs a text with at least one sign")
    return line


KINDS = {
    "wish": _wish,
    "place": _one_of(PLACES),
    "do": _one_of(actions.BY_NAME),
    "say": _text,
    "explore": _yes,
    "camera": _yes,
    "stop": _yes,
    "leave": _yes,
}


def _no_number(name: str) -> float:
    raise WrongMessage(f"{name} is no number")


def loads(data: bytes) -> dict[str, object]:
    """Args:
        data: JSON text.

    Returns:
        The object in it.

    Raises:
        WrongMessage: it is no JSON object.
    """
    try:
        message = json.loads(data, parse_constant=_no_number)
    except (ValueError, RecursionError) as error:
        raise WrongMessage("this is no JSON") from error
    if not isinstance(message, dict):
        raise WrongMessage("this is no JSON object")
    return message


def read(message: dict[str, object]) -> Message:
    """Args:
        message: seen, the last tick the driver got, and one of KINDS with its value.

    Returns:
        The checked message.

    Raises:
        WrongMessage: something is missing, unknown or out of its range.
    """
    seen = message.get("seen")
    if type(seen) is not int or seen < 0:
        raise WrongMessage("seen has to be the last tick")
    kinds = message.keys() - {"seen"}
    if len(kinds) != 1 or not kinds <= KINDS.keys():
        raise WrongMessage(f"a message holds seen and one of {', '.join(KINDS)}")
    kind = kinds.pop()
    return Message(kind, KINDS[kind](message[kind]), seen)
