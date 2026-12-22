from __future__ import annotations

import os
from pathlib import Path

NODES = Path("/dev/input")
SYSTEM = Path("/sys/class/input")
WORD = 64
FIRST_BUTTON = 0x120
LAST_BUTTON = 0x13F
BUTTONS = ((1 << (LAST_BUTTON - FIRST_BUTTON + 1)) - 1) << FIRST_BUTTON


def _keys(listing: str) -> int:
    keys = 0
    for word in listing.split():
        keys = keys << WORD | int(word, 16)
    return keys


def present(nodes: Path, system: Path) -> list[str]:
    """Args:
        nodes: the folder of the input nodes this program may open.
        system: the folder where the kernel describes them.

    Returns:
        The names of the nodes that belong to a gamepad or joystick, sorted.
    """
    found = []
    for node in nodes.glob("event*"):
        try:
            listing = (system / node.name / "device" / "capabilities" / "key").read_text(encoding="ascii")
        except OSError:
            continue
        if _keys(listing) & BUTTONS and os.access(node, os.R_OK):
            found.append(node.name)
    return sorted(found)
