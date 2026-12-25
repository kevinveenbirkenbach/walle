from __future__ import annotations

from pathlib import Path

STATE = Path("/run/walle-cozmo-wifi/state")
SENTENCES = {
    "absent": "The WiFi stick for Cozmo is not there. Somebody has to plug it in, then wait a minute.",
    "listening": "The WiFi stick for Cozmo has just started to listen. Ask again in a minute.",
    "deaf": "The WiFi stick hears no network at all, so nobody can tell whether Cozmo sleeps. "
    "When that stays so for ten minutes, somebody has to pull the stick out and plug it in again.",
    "asleep": "Cozmo sleeps. To wake it up, somebody has to lift it and put it on its charger.",
    "refused": "Cozmo is awake, but it has not let walle in yet. Ask again in a minute. "
    "When that stays so, its password has changed or another device talks to it.",
    "joined": "Cozmo is on the WiFi, but it does not answer yet. Ask again in a minute.",
}
UNKNOWN = "The WiFi for Cozmo is not running. Ask again in a minute, then check: systemctl status walle-cozmo-wifi"


def absence() -> str:
    """Returns:
        The sentence that says why there is no connection to Cozmo.
    """
    try:
        return SENTENCES[_word()]
    except (OSError, ValueError, KeyError):
        return UNKNOWN


def joined() -> bool:
    """Returns:
        Whether the stick is on the WiFi of Cozmo.
    """
    try:
        return _word() == "joined"
    except (OSError, ValueError):
        return False


def _word() -> str:
    return STATE.read_text(encoding="utf-8").strip()
