from __future__ import annotations

import re
from pathlib import Path

ASOUND = Path("/proc/asound")
DEVICES = Path("/dev/snd")
CARD = re.compile(r"^\s*(\d+)\s*\[[^\]]*\]:\s*(.+)$")
CLOSED = "closed"


class Missing(Exception):
    pass


class Unknown(Missing):
    pass


def numbers(name: str, asound: Path) -> list[int]:
    """Args:
        name: part of the name the sound card shows.
        asound: folder where the kernel lists its sound cards.

    Returns:
        The number of every card with that name.

    Raises:
        Missing: the kernel lists no sound card at all.
        Unknown: the list is there but cannot be read.
    """
    try:
        lines = (asound / "cards").read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError as error:
        raise Missing(f"no sound card is there, so {name} is missing too") from error
    except OSError as error:
        raise Unknown(f"{asound / 'cards'} cannot be read: {error.strerror}") from error
    return [int(card[1]) for card in map(CARD.match, lines) if card and name in card[2]]


def number(name: str, asound: Path) -> int:
    """Args:
        name: part of the name the sound card shows, such as "Coolpo Pana Audio".
        asound: folder where the kernel lists its sound cards.

    Returns:
        The number the card has now; it moves with every restart.

    Raises:
        Missing: no card, or more than one, has that name.
    """
    found = numbers(name, asound)
    if len(found) == 1:
        return found[0]
    raise Missing(f"no sound card is named {name}" if not found else f"{len(found)} sound cards are named {name}")


def _status(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def recording(card: int, asound: Path) -> bool:
    """Args:
        card: number of the sound card.
        asound: folder where the kernel lists its sound cards.

    Returns:
        True while any program holds a microphone of that card open, as the kernel sees it; also when the kernel does not tell.
    """
    for microphone in (asound / f"card{card}").glob("pcm*c"):
        found = [_status(part / "status") for part in microphone.glob("sub*")]
        if not found or any(status != CLOSED for status in found):
            return True
    return False
