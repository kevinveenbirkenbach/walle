from __future__ import annotations

import fcntl
import json
import os
import stat
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from scripts.household.screen import files
from scripts.household.screen.config import UNIT

SHOWS = ("face", "films", "games", "photos", "off")
REMOTE = ("films", "games")
ALARMS = ("smoke", "water", "fire")
CARD_LIMIT = 120
VISIT_LIMIT = 64
KEYS = ("tab", "back", "enter", "up", "down", "left", "right", "escape", "space")
KEY_LIMIT = 20
FILE_NAME = "control.json"
MODE = 0o664
LIMIT = 16384
LOCK_SECONDS = 5
LOCK_PAUSE = 0.02
FAR = 1e11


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
    guests: str
    keys: str
    keys_at: float
    asked: float


def first(now: float) -> Control:
    """Args:
        now: the time of the first start.

    Returns:
        The face with no card and no native program.
    """
    return Control(show="face", run="", card="", alarm="", card_until=0.0, news=now, guests="", keys="", keys_at=0.0, asked=0.0)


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


def live(control: Control, now: float) -> str:
    """Args:
        control: what is on.
        now: the time.

    Returns:
        The alarm whose card is still shown, or an empty text.
    """
    return control.alarm if control.alarm and now < control.card_until else ""


def overtaken(control: Control, began: float, now: float) -> bool:
    """Args:
        control: what is on.
        began: the time a command began.
        now: the time.

    Returns:
        Whether a later command already changed the picture. A time ahead of the clock comes from before the clock was set back and counts as none.
    """
    return began < control.asked <= now


def fallen(control: Control, text: str, now: float, until: float) -> Control:
    """Args:
        control: what is on.
        text: what the face says about the picture that failed, or an empty text.
        now: the time.
        until: the time that card leaves.

    Returns:
        The face with that card. An alarm that is still shown stays in its place.
    """
    face = to_face(control, now)
    if live(control, now):
        return with_card(face, control.card, control.alarm, control.card_until)
    return with_card(face, text, "", until) if text else face


def to_face(control: Control, now: float) -> Control:
    """Args:
        control: what is on.
        now: the time of the change.

    Returns:
        The face with no native program and no card. Photos are released for no guest visit any more, and no key waits to be pressed.
    """
    return replace(control, show="face", run="", card="", alarm="", card_until=0.0, news=now, guests="", keys="")


def _line(text: object, limit: int) -> bool:
    return isinstance(text, str) and len(text) <= limit and (not text or text.isprintable())


def _texts(control: Control) -> bool:
    if not all(isinstance(value, str) for value in (control.show, control.run, control.alarm)):
        return False
    if not _line(control.card, CARD_LIMIT) or not _line(control.guests, VISIT_LIMIT):
        return False
    unit = not control.run or bool(UNIT.fullmatch(control.run))
    return unit and control.show in SHOWS and control.alarm in ("", *ALARMS)


def _times(control: Control) -> bool:
    times = (control.card_until, control.news, control.keys_at, control.asked)
    return all(isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= FAR for value in times)


def _keys(control: Control) -> bool:
    if not isinstance(control.keys, str):
        return False
    words = control.keys.split(" ") if control.keys else []
    return len(words) <= KEY_LIMIT and all(word in KEYS for word in words)


def _valid(control: Control) -> bool:
    return _texts(control) and _times(control) and _keys(control)


def _checked(data: object, path: Path) -> Control:
    try:
        control = Control(**data)
    except TypeError as error:
        raise ControlError(f"{path} lacks fields of a control file; restart walle-screen.service to rewrite it") from error
    if not _valid(control):
        raise ControlError(f"{path} holds values no control file may have; restart walle-screen.service to rewrite it")
    return control


def read(run_dir: Path) -> Control:
    """Args:
        run_dir: the folder of the control file.

    Returns:
        What is on.

    Raises:
        ControlError: the file is missing, unreadable, no regular file, closed to the group, too large or malformed.
    """
    path = run_dir / FILE_NAME
    try:
        data = json.loads(files.small(path, LIMIT).decode("utf-8"))
        shared = stat.S_IMODE(os.lstat(path).st_mode) & MODE == MODE
    except OSError as error:
        raise ControlError(f"{path} cannot be read ({error.strerror}); start walle-screen.service, which writes it") from error
    except (ValueError, RecursionError) as error:
        raise ControlError(f"{path} is no JSON; restart walle-screen.service to rewrite it") from error
    if not shared:
        raise ControlError(f"{path} is closed to the group walle-screen; restart walle-screen.service to rewrite it")
    return _checked(data, path)


def _aside(run_dir: Path) -> None:
    path = run_dir / FILE_NAME
    if path.is_dir() and not path.is_symlink():
        os.rename(path, tempfile.mkdtemp(dir=run_dir, prefix=f".{FILE_NAME}.aside."))


def _write(run_dir: Path, control: Control) -> None:
    path = run_dir / FILE_NAME
    if not _valid(control):
        raise ControlError(f"{path} would get values no control file may have; nothing was written")
    _aside(run_dir)
    descriptor, draft = tempfile.mkstemp(dir=run_dir, prefix=f".{FILE_NAME}.")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as target:
            os.fchmod(target.fileno(), MODE)
            target.write(json.dumps(asdict(control)))
        os.replace(draft, path)
    except OSError:
        Path(draft).unlink(missing_ok=True)
        raise


@contextmanager
def _locked(run_dir: Path) -> Iterator[None]:
    try:
        descriptor = os.open(run_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    except (FileNotFoundError, NotADirectoryError) as error:
        raise ControlError(f"{run_dir} is no folder ({error.strerror}); start walle-screen.service, which creates it") from error
    try:
        deadline = time.monotonic() + LOCK_SECONDS
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise ControlError(f"{run_dir} stays locked by another program for {LOCK_SECONDS} seconds; restart walle-screen.service") from None
                time.sleep(LOCK_PAUSE)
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
        ControlError: the folder is missing or another program keeps it locked.
        OSError: the folder cannot be written.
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
        ControlError: the file or its folder is missing, the file is unreadable or malformed, the change holds values no control file may have, or another program keeps the folder locked.
        OSError: the folder cannot be written.
    """
    with _locked(run_dir):
        control = change(read(run_dir))
        _write(run_dir, control)
        return control
