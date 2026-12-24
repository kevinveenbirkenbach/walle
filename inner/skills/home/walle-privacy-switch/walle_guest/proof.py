import contextlib
import hmac
import json
import math
import secrets
import time

from walle_common import Trouble, tell

from . import shared
from .settings import GuestError

DIGITS = 6
LIFE = 600
PAUSE = 60
LONGEST = 3600
TRIES = 3
MANY = 9
WARNING = "Somebody keeps writing wrong codes to end guest mode. It is still on."


def recall(settings):
    try:
        kept = json.loads(settings.code_file.read_text(encoding="utf-8"))
        return {name: record for name, record in kept.items() if {"code", "at", "left", "wrong"} <= set(record)}
    except (FileNotFoundError, ValueError, AttributeError, TypeError):
        return {}


def young(record, seconds):
    return 0 <= time.time() - record["at"] < seconds


def pause(record):
    """
    Args:
        record: the last code of a resident.

    Returns:
        Seconds until that resident gets the next one; it doubles with every three wrong tries since guest mode began.
    """
    return min(PAUSE * 2 ** (record["wrong"] // TRIES), LONGEST)


def keep(settings, sender, record):
    kept = {name: other for name, other in recall(settings).items() if name != sender}
    shared.put(settings.code_file, json.dumps({**kept, sender: record} if record else kept), 0o600)


def ask(settings, sender):
    """
    Args:
        settings: the Settings.
        sender: chat id of a resident.

    Raises:
        GuestError: that resident got a code just now, or it cannot be sent.
    """
    code = f"{secrets.randbelow(10**DIGITS):0{DIGITS}}"
    with shared.alone(settings):
        last = recall(settings).get(sender)
        if last and young(last, pause(last)):
            minutes = math.ceil((last["at"] + pause(last) - time.time()) / 60)
            raise GuestError(f"Guest mode is still on. That resident has a code already; when it is used up, wait {minutes} min for the next one.")
        wrong = last["wrong"] if last else 0
        keep(settings, sender, {"code": code, "at": time.time(), "left": TRIES, "wrong": wrong})
    try:
        tell(settings.tell, settings.residents[sender], settings.code_text.replace("{code}", code))
    except Trouble as error:
        with shared.alone(settings):
            if recall(settings).get(sender, {}).get("code") == code:
                keep(settings, sender, last)
        raise GuestError(f"Guest mode is still on. {error}") from error
    if wrong >= MANY:
        with contextlib.suppress(Trouble):
            tell(settings.tell, settings.household, WARNING)


def check(settings, sender, code):
    """
    Args:
        settings: the Settings; the lock is held.
        sender: chat id of a resident.
        code: what that resident read in the own chat.

    Raises:
        GuestError: the code is wrong, old or used up.
    """
    kept = recall(settings)
    if sender not in kept or not young(kept[sender], LIFE) or kept[sender]["left"] < 1:
        raise GuestError("Guest mode is still on. There is no code for that resident any more; run off without a code for a new one.")
    record = kept[sender]
    keep(settings, sender, {**record, "left": record["left"] - 1, "wrong": record["wrong"] + 1})
    if not hmac.compare_digest(record["code"].encode(), code.strip().encode(errors="surrogateescape")):
        raise GuestError("Guest mode is still on. That code is wrong.")
