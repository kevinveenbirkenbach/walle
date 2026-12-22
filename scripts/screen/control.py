from __future__ import annotations

import fcntl
import json
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path

SHOWS = ("face", "films", "games", "photos", "off")
REMOTE = ("films", "games")
ALARMS = ("smoke", "water", "fire")
FILE_NAME = "control.json"
MODE = 0o664


class ControlError(Exception):
    pass


@dataclass(frozen=True)
class Control:
    show: str
    run: str
    card: str
    alarm: str
    card_until: float
    news: float


def first(now: float) -> Control:
    """Args:
        now: the time of the first start.

    Returns:
        The face with no card and no native program.
    """
    return Control(show="face", run="", card="", alarm="", card_until=0.0, news=now)


def with_card(control: Control, text: str, alarm: str, until: float) -> Control:
    """Args:
        control: what is on.
        text: the card's text.
        alarm: smoke, water, fire or an empty text.
        until: the time the card leaves.

    Returns:
        The same picture with that card.
    """
    return replace(control, card=text, alarm=alarm, card_until=until)


def to_face(control: Control, now: float) -> Control:
    """Args:
        control: what is on.
        now: the time of the change.

    Returns:
        The face with no native program and no card.
    """
    return replace(control, show="face", run="", card="", alarm="", card_until=0.0, news=now)


def _checked(data: object, path: Path) -> Control:
    try:
        control = Control(**data)
    except TypeError as error:
        raise ControlError(f"{path} does not hold the fields of a control file; restart walle-screen.service to rewrite it") from error
    texts = all(isinstance(value, str) for value in (control.show, control.run, control.card, control.alarm))
    times = all(isinstance(value, (int, float)) for value in (control.card_until, control.news))
    if not texts or not times or control.show not in SHOWS or control.alarm not in ("", *ALARMS):
        raise ControlError(f"{path} holds values no control file may have; restart walle-screen.service to rewrite it")
    return control


def read(run_dir: Path) -> Control:
    """Args:
        run_dir: the folder of the control file.

    Returns:
        What is on.

    Raises:
        ControlError: the file is missing, unreadable or malformed.
    """
    path = run_dir / FILE_NAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ControlError(f"{path} cannot be read ({error.strerror}); start walle-screen.service, which writes it") from error
    except ValueError as error:
        raise ControlError(f"{path} is no JSON; restart walle-screen.service to rewrite it") from error
    return _checked(data, path)


def _write(run_dir: Path, control: Control) -> None:
    path = run_dir / FILE_NAME
    draft = run_dir / f".{FILE_NAME}.{os.getpid()}"
    draft.write_text(json.dumps(asdict(control)), encoding="utf-8")
    os.chmod(draft, MODE)
    os.replace(draft, path)


@contextmanager
def _locked(run_dir: Path) -> Iterator[None]:
    descriptor = os.open(run_dir, os.O_RDONLY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)


def reset(run_dir: Path, now: float) -> Control:
    """Args:
        run_dir: the folder of the control file.
        now: the time of the reset.

    Returns:
        The face with no card and no native program, already written.

    Raises:
        OSError: the folder is missing or cannot be written.
    """
    with _locked(run_dir):
        control = first(now)
        _write(run_dir, control)
        return control


def update(run_dir: Path, change: Callable[[Control], Control]) -> Control:
    """Args:
        run_dir: the folder of the control file.
        change: turns what is on into what is on next.

    Returns:
        What is on next, already written; concurrent updates run one after the other.

    Raises:
        ControlError: the file is missing, unreadable or malformed.
        OSError: the folder is missing or cannot be written.
    """
    with _locked(run_dir):
        control = change(read(run_dir))
        _write(run_dir, control)
        return control
