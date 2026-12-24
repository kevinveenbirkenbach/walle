from __future__ import annotations

import json
from pathlib import Path

from scripts.household.screen import files

STATES = ("idle", "listening", "thinking", "speaking", "muted", "guest", "hot")
LIMIT = 16384


def _text(value: object) -> str:
    return str(value) if isinstance(value, (str, int, float)) and not isinstance(value, bool) else ""


def _idle() -> dict[str, str]:
    return {"state": "idle", "since": "", "by": ""}


def read(path: Path) -> dict[str, str]:
    """Args:
        path: the shared state file that other services replace by rename.

    Returns:
        Its state, since and by as text; idle when the file is missing, unreadable, no regular file, too large, no JSON object or names no known state.
    """
    try:
        data = json.loads(files.small(path, LIMIT).decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return _idle()
    if not isinstance(data, dict) or data.get("state") not in STATES:
        return _idle()
    return {"state": data["state"], "since": _text(data.get("since")), "by": _text(data.get("by"))}
