from __future__ import annotations

import json
import os
from datetime import datetime

from .settings import Settings

CAMERA_ALLOWED = frozenset({"idle", "listening", "thinking", "speaking", "hot"})
CAMERA_REFUSED = {
    "guest": "The camera stays off, because guests are here.",
    "muted": "The camera stays off, because walle is muted.",
}


class House:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def quiet(self) -> bool:
        """Returns:
            True within the quiet hours of the house.
        """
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
            return f"The camera stays off, because {state_file} is missing."
        except (OSError, ValueError, KeyError, TypeError):
            return f"The camera stays off, because {state_file} cannot be read."
        if state in CAMERA_ALLOWED:
            return ""
        if state in CAMERA_REFUSED:
            return CAMERA_REFUSED[state]
        return f"The camera stays off, because {state_file} names an unknown state."
