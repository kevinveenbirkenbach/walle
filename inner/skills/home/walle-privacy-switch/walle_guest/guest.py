import json
import time
from functools import partial
from pathlib import Path

from walle_common import Trouble

from . import closing, devices, holders, proof, shared
from .settings import GuestError

PROC = Path("/proc")
PATIENCE = 5
GRACE = 1.5
PAUSE = 0.1


def is_on(settings):
    return settings.keep_file.exists() or settings.boot_file.exists() or shared.says_guest(settings)


def attempt(problems, step, *arguments):
    try:
        return step(*arguments)
    except Trouble as error:
        problems.append(str(error).removesuffix("."))
    except OSError as error:
        problems.append(f"{error.filename} cannot be used: {error.strerror}")
    return None


def remember(settings):
    folders, rights, units = recall(settings) if settings.keep_file.exists() else ([], {}, [])
    kept = {
        "folders": list(dict.fromkeys([*folders, *settings.memory_dirs])),
        "rights": {**closing.rights(settings.memory_dirs), **rights},
        "units": list(dict.fromkeys([*units, *waiting(settings), *closing.running(settings.units)])),
    }
    shared.put(settings.keep_file, json.dumps(kept), 0o600)
    settings.later_file.unlink(missing_ok=True)


def waiting(settings):
    try:
        return list(json.loads(settings.later_file.read_text(encoding="utf-8")))
    except (FileNotFoundError, ValueError, TypeError):
        return []


def recall(settings):
    try:
        kept = json.loads(settings.keep_file.read_text(encoding="utf-8"))
        return list(kept["folders"]), dict(kept["rights"]), list(kept["units"])
    except (FileNotFoundError, ValueError, KeyError, TypeError) as error:
        raise GuestError(f"{settings.keep_file} has lost what was open, so open services and memory folders by hand.") from error


def close_memory(settings):
    if not settings.keep_file.exists():
        raise GuestError("The memory folders stay open, because their rights are not written down.")
    taken = closing.lock(settings)
    folders, rights, units = recall(settings)
    if set(taken) - set(rights):
        shared.put(settings.keep_file, json.dumps({"folders": folders, "rights": {**taken, **rights}, "units": units}), 0o600)


def persist(settings):
    settings.boot_file.parent.mkdir(parents=True, exist_ok=True)
    shared.put(settings.boot_file, shared.boot_rule(settings), shared.READABLE)


def keep_settings(settings):
    """
    Args:
        settings: the Settings; their file is copied.
    """
    shared.put(settings.last_file, settings.source.read_text(encoding="utf-8"), 0o600)


def outdated(settings):
    return not settings.boot_file.exists() or settings.boot_file.read_text(encoding="utf-8") != shared.boot_rule(settings)


def scan(settings):
    return holders.scan(settings.devices, PROC, closing.files(settings.memory_dirs))


def released(settings):
    end = time.monotonic() + PATIENCE
    while True:
        found, hidden = scan(settings)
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
        problems.append(f"{settings.state} does not say guest, because {shared.writer(settings)} changed it")
    if not settings.boot_file.exists():
        problems.append("a restart would end it")
    problems += [f"{path} can still be opened" for path in devices.opened(settings.devices)]
    return problems + (attempt(problems, closing.still_open, settings) or [])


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
    attempt([], shared.close_ears, settings)
    attempt([], shared.announce, settings)
    with shared.alone(settings):
        for step in (shared.close_ears, shared.announce, devices.shut, persist, keep_settings, remember, close_memory, closing.watch, closing.stop):
            attempt(problems, step, settings)
        found, hidden = released(settings)
        attempt(problems, shared.announce, settings)
        problems += leaks(settings, found, hidden)
    if problems:
        raise GuestError(f"Guest mode is on, but not tight: {'; '.join(problems)}.")
    return "Guest mode is on: microphone, camera, recognition of people and new memories are off."


def off(settings, sender, code):
    """
    Args:
        settings: the Settings.
        sender: chat id of who asks, as platform:id.
        code: what that resident read in the own chat, or None to send one there.

    Returns:
        One sentence.

    Raises:
        GuestError: the sender is no resident, the code is missing or wrong, or something does not open again.
    """
    if sender not in settings.residents:
        raise GuestError("Only a resident can end guest mode, in the chat.")
    if not is_on(settings):
        return "Guest mode is off already."
    if code is None:
        proof.ask(settings, sender)
        raise GuestError("Guest mode is still on. A code went to the own chat of that resident; run off again with it.")
    with shared.alone(settings):
        proof.check(settings, sender, code)
        return reopen(settings)


def held(settings):
    return f"; the mute button is still pressed, so {', '.join(units)} waits for it" if (units := waiting(settings)) else ""


def silence(settings, units):
    """
    Args:
        settings: the Settings; guest mode has just given its mute file back.
        units: the services that ran before guest mode.
    """
    end = time.monotonic() + GRACE
    while units and not settings.mute.exists() and time.monotonic() < end:
        time.sleep(PAUSE)


def still_closed(settings):
    """
    Args:
        settings: the Settings; guest mode has given back its devices, its mute file and its state.

    Returns:
        The device files that stay closed.
    """
    end = time.monotonic() + PATIENCE
    while (found := devices.closed(settings)) and not settings.mute.exists() and time.monotonic() < end:
        time.sleep(PAUSE)
    return found


def start_units(settings, units):
    """
    Args:
        settings: the Settings.
        units: the services that ran before guest mode; while the mute button is pressed they stay closed and the keeper starts them later.
    """
    if settings.mute.exists():
        shared.put(settings.later_file, json.dumps(units), 0o600)
        closing.watch(settings)
    else:
        closing.start(settings, units)


def reopen(settings):
    problems = []
    folders, rights, units = attempt(problems, recall, settings) or ([], {}, [])  # nocheck: clean.default-value -- the missing file is named and the rest opens
    attempt(problems, closing.unlock, folders, rights)
    attempt(problems, devices.release, settings)
    attempt(problems, lambda: settings.boot_file.unlink(missing_ok=True))
    attempt(problems, shared.open_ears, settings)
    silence(settings, units)
    if settings.mute.exists():
        attempt(problems, shared.put, settings.state, shared.state_text("muted", shared.now()), shared.READABLE)
    else:
        attempt(problems, shared.release, settings)
    closed = still_closed(settings)
    if closed and not settings.mute.exists():
        problems.append(f"{', '.join(closed)} stays closed until the box restarts")
    attempt(problems, start_units, settings, units)
    for path in (settings.keep_file, settings.code_file):
        attempt(problems, partial(path.unlink, missing_ok=True))
    if problems:
        raise GuestError(f"Guest mode is off, but {'; '.join(problems)}.")
    return ended(settings, closed)


def ended(settings, closed):
    """
    Args:
        settings: the Settings; guest mode is off.
        closed: device files that stay closed as long as the mute button is pressed.

    Returns:
        One sentence.
    """
    names = f", and {', '.join(closed)} is still closed" if closed else ""
    if waiting(settings):
        return f"Guest mode is off{held(settings)}{names}."
    if settings.mute.exists():
        return f"Guest mode is off; the mute button is still pressed{names}."
    return "Guest mode is off: microphone, camera, recognition of people and new memories may work again."


def absent(settings):
    """
    Args:
        settings: the Settings.

    Returns:
        One sentence.

    Raises:
        GuestError: guest mode is on.
    """
    if is_on(settings):
        raise GuestError("Guest mode is on.")
    return "No guest is here."


def status(settings):
    """
    Args:
        settings: the Settings.

    Returns:
        One sentence.

    Raises:
        GuestError: guest mode is on and something is still open; the message names it.
    """
    if not is_on(settings):
        found, _hidden = holders.scan(settings.devices, PROC, {})
        holding = "; ".join(map(str, found)) if found else "no process holds microphone or camera"
        return f"Guest mode is off; {holding}{held(settings)}."
    found, hidden = scan(settings)
    if problems := leaks(settings, found, hidden):
        raise GuestError(f"Guest mode is on, but not tight: {'; '.join(problems)}.")
    return f"Guest mode is on since {shared.on_since(settings)} and no process holds microphone or camera."
