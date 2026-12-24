from __future__ import annotations

import ctypes
import json
import os
import struct
import sys
from datetime import datetime
from pathlib import Path

from .settings import Settings, load

CAMERA_ALLOWED = frozenset({"idle", "listening", "thinking", "speaking", "hot"})
CAMERA_REFUSED = {
    "guest": "The camera stays off, because guests are here.",
    "muted": "The camera stays off, because walle is muted.",
}

TIMEX_BYTES = 256
MAX_ERROR_AT = 3 * struct.calcsize("l")
SURE_MICROSECONDS = 16_000_000


def clock_is_set() -> bool:
    """Returns:
        True when a time server has set the clock of this machine, as systemd decides it.
    """
    timex = ctypes.create_string_buffer(TIMEX_BYTES)
    if ctypes.CDLL(None).adjtimex(timex) < 0:
        return False
    return struct.unpack_from("l", timex, MAX_ERROR_AT)[0] < SURE_MICROSECONDS


class House:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._clock_was_set = False

    def quiet(self) -> str:
        """Returns:
            Why the house wants silence now, or an empty text. A clock that
            nobody has set since the start may be hours wrong.
        """
        self._clock_was_set = self._clock_was_set or clock_is_set()
        if not self._clock_was_set:
            return "The clock of this house is not set yet"
        return "These are the quiet hours" if self._night() else ""

    def _night(self) -> bool:
        now = datetime.now(self._settings.timezone).time()
        begin, end = self._settings.quiet_from, self._settings.quiet_to
        if begin < end:
            return begin <= now < end
        return now >= begin or now < end

    def camera_refusal(self) -> str:
        """Returns:
            The sentence that says why the camera stays off, or an empty text.
        """
        mute, state_file = self._settings.mute_file, self._settings.state_file
        try:
            os.lstat(mute)
            return f"The camera stays off, because {mute} is set."
        except FileNotFoundError:
            pass
        except OSError:
            return f"The camera stays off, because {mute} cannot be checked."
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))["state"]
        except FileNotFoundError:
            return f"The camera stays off, because {state_file} is missing. Check walle-voice.service."
        except (OSError, ValueError, KeyError, TypeError):
            return f"The camera stays off, because {state_file} cannot be read."
        if not isinstance(state, str):
            return f"The camera stays off, because {state_file} names an unknown state."
        if state in CAMERA_ALLOWED:
            return ""
        if state in CAMERA_REFUSED:
            return CAMERA_REFUSED[state]
        return f"The camera stays off, because {state_file} names an unknown state."


if __name__ == "__main__":
    refusal = House(load(Path(sys.argv[1]))).camera_refusal()
    if refusal:
        print("NOTE: Camera and visual charger search unavailable. Check walle-voice.service and privacy settings.")
