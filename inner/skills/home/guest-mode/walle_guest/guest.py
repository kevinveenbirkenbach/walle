import json
import os
import time
from pathlib import Path

from . import closing, holders, shared
from .settings import GuestError

PROC = Path("/proc")
PATIENCE = 5
PAUSE = 0.1
PLATFORM = "HERMES_SESSION_PLATFORM"
ACTOR = "HERMES_SESSION_ACTOR_ID"


def is_on(settings):
    return settings.keep_file.exists() or settings.boot_file.exists() or shared.says_guest(settings)


def attempt(problems, step, *arguments):
    try:
        return step(*arguments)
    except GuestError as error:
        problems.append(str(error).removesuffix("."))
    except OSError as error:
        problems.append(f"{error.filename} cannot be used: {error.strerror}")
    return None


def remember(settings):
    if settings.keep_file.exists():
        # A second on would remember the closed rights as the open ones.
        return
    kept = {"rights": closing.rights(settings.memory_dirs), "units": closing.running(settings.units)}
    shared.put(settings.keep_file, json.dumps(kept), 0o600)


def recall(settings):
    try:
        kept = json.loads(settings.keep_file.read_text(encoding="utf-8"))
        return dict(kept["rights"]), list(kept["units"])
    except (FileNotFoundError, ValueError, KeyError, TypeError) as error:
        raise GuestError(f"{settings.keep_file} does not say what was open, so open services and memory folders by hand.") from error


def close_memory(settings):
    if not settings.keep_file.exists():
        raise GuestError("The memory folders stay open, because their rights are not written down.")
    closing.lock(settings.memory_dirs)


def persist(settings):
    settings.boot_file.parent.mkdir(parents=True, exist_ok=True)
    shared.put(settings.boot_file, shared.boot_rule(settings))


def released(settings):
    end = time.monotonic() + PATIENCE
    while True:
        found, hidden = holders.scan(settings.devices, PROC)
        if not found or time.monotonic() > end:
            return found, hidden
        time.sleep(PAUSE)


def leaks(settings, found, hidden):
    """
    Args:
        settings: the Settings.
        found: the Holders.
        hidden: number of processes nobody could look into.

    Returns:
        What contradicts guest mode, one text each.
    """
    problems = [str(holder) for holder in found]
    if hidden:
        problems.append(f"{hidden} processes cannot be looked into, so run it as root")
    if not settings.mute.exists():
        problems.append(f"{settings.mute} is missing")
    if not shared.says_guest(settings):
        state = shared.read_state(settings.state)
        problems.append(f"{settings.state} says {state.get('state', 'nothing')}, written by {state.get('by', 'nobody')}")
    if not settings.boot_file.exists():
        problems.append("a restart would end it")
    problems += [f"{folder} still takes new memories" for folder in closing.writable(settings.memory_dirs)]
    problems += [f"{unit} still runs" for unit in attempt(problems, closing.running, settings.units) or ()]
    return problems


def on(settings):
    """
    Args:
        settings: the Settings.

    Returns:
        One sentence.

    Raises:
        GuestError: guest mode is on, but something is still open; the message names it.
    """
    problems = []
    # Mute first, before the lock: another on or off can hold the lock for seconds.
    attempt([], shared.close_ears, settings)
    attempt([], shared.announce, settings)
    with shared.alone(settings):
        for step in (shared.close_ears, shared.announce, persist, remember, close_memory, closing.stop):
            attempt(problems, step, settings)
        found, hidden = released(settings)
        attempt(problems, shared.announce, settings)
        problems += leaks(settings, found, hidden)
    if problems:
        raise GuestError(f"Guest mode is on, but not tight: {'; '.join(problems)}.")
    return "Guest mode is on: microphone, camera, recognition of people and new memories are off."


def allowed(settings, sender, environ=None):
    """
    Args:
        settings: the Settings.
        sender: chat id of who asks, as platform:id.
        environ: mapping with what Hermes says about the message, the environment when left out.

    Returns:
        True when the sender is a resident and Hermes does not name somebody else.
    """
    environ = os.environ if environ is None else environ
    if environ.get(PLATFORM) is not None and sender != f"{environ[PLATFORM]}:{environ.get(ACTOR, '')}":
        return False
    return sender in settings.residents


def off(settings, sender):
    """
    Args:
        settings: the Settings.
        sender: chat id of who asks, as platform:id.

    Returns:
        One sentence.

    Raises:
        GuestError: the sender is no resident, or something does not open again.
    """
    if not allowed(settings, sender):
        raise GuestError("Only a resident can end guest mode, in the chat.")
    with shared.alone(settings):
        return reopen(settings) if is_on(settings) else "Guest mode is off already."


def reopen(settings):
    problems = []
    rights, units = attempt(problems, recall, settings) or ({}, [])
    attempt(problems, closing.unlock, rights)
    attempt(problems, lambda: settings.boot_file.unlink(missing_ok=True))
    attempt(problems, shared.open_ears, settings)
    attempt(problems, shared.put, settings.state, shared.state_text("muted" if settings.mute.exists() else "idle"))
    attempt(problems, closing.start, settings, units)
    attempt(problems, lambda: settings.keep_file.unlink(missing_ok=True))
    if problems:
        raise GuestError(f"Guest mode is off, but {'; '.join(problems)}.")
    if settings.mute.exists():
        return "Guest mode is off; the mute button is still pressed."
    return "Guest mode is off: microphone, camera, recognition of people and new memories may work again."


def status(settings):
    """
    Args:
        settings: the Settings.

    Returns:
        One sentence.

    Raises:
        GuestError: guest mode is on and something is still open; the message names it.
    """
    found, hidden = holders.scan(settings.devices, PROC)
    if not is_on(settings):
        holding = "; ".join(map(str, found)) or "no process holds microphone or camera"
        return f"Guest mode is off; {holding}."
    if problems := leaks(settings, found, hidden):
        raise GuestError(f"Guest mode is on, but not tight: {'; '.join(problems)}.")
    return f"Guest mode is on since {shared.read_state(settings.state).get('since')} and no process holds microphone or camera."
