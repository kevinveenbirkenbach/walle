from __future__ import annotations

TOOL = "wtype"
PAUSE_MS = "150"
PRESSES = {
    "tab": ("-k", "Tab"),
    "back": ("-M", "shift", "-k", "Tab", "-m", "shift"),
    "enter": ("-k", "Return"),
    "up": ("-k", "Up"),
    "down": ("-k", "Down"),
    "left": ("-k", "Left"),
    "right": ("-k", "Right"),
    "escape": ("-k", "Escape"),
    "space": ("-k", "space"),
}


def command(words: list[str]) -> list[str]:
    """Args:
        words: names of keys, each one of PRESSES.

    Returns:
        The command of the virtual keyboard that presses them one after the other, with a short pause after each.

    Raises:
        KeyError: a word names no key.
    """
    # the compositor drops a key that comes before it has taken the keyboard's layout, so a pause comes first
    parts = [TOOL, "-s", PAUSE_MS]
    for word in words:
        parts.extend([*PRESSES[word], "-s", PAUSE_MS])
    return parts
