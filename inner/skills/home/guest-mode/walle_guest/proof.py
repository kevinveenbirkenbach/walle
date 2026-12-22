import hmac
import json
import secrets
import time

from walle_common import Trouble, tell

from . import shared
from .settings import GuestError

DIGITS = 6
LIFE = 600
PAUSE = 60
TRIES = 3


def recall(settings):
    try:
        kept = json.loads(settings.code_file.read_text(encoding="utf-8"))
        return {name: record for name, record in kept.items() if {"code", "at", "left"} <= set(record)}
    except (FileNotFoundError, ValueError, AttributeError, TypeError):
        return {}


def young(record, seconds):
    return 0 <= time.time() - record["at"] < seconds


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
        kept = recall(settings)
        if sender in kept and young(kept[sender], PAUSE):
            raise GuestError("Guest mode is still on. That resident got a code less than a minute ago; take that one or wait a minute.")
        keep(settings, sender, {"code": code, "at": time.time(), "left": TRIES})
    try:
        tell(settings.tell, settings.residents[sender], settings.code_text.replace("{code}", code))
    except Trouble as error:
        with shared.alone(settings):
            # Exception: this chat may have hung for so long that a newer code is on its way already.
            if recall(settings).get(sender, {}).get("code") == code:
                keep(settings, sender, None)
        raise GuestError(f"Guest mode is still on. {error}") from error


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
    # Exception: the try counts before the code is compared, so a crash gives nobody one more.
    keep(settings, sender, {**record, "left": record["left"] - 1})
    if not hmac.compare_digest(record["code"].encode(), code.strip().encode(errors="surrogateescape")):
        raise GuestError("Guest mode is still on. That code is wrong.")
