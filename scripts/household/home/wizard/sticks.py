from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

import yaml

from .terminal import Stop, Terminal

KNOWN = Path(__file__).parent.parent / "known.yml"
FIELDS = 6


@dataclass(frozen=True)
class Usb:
    port: str
    id: str
    maker: str
    product: str
    serial: str
    ttys: str

    @property
    def label(self) -> str:
        words = [word for word in (self.maker, self.product) if word]
        if not words:
            return f"a device without a name (USB {self.id})"
        return f"{' '.join(words)} (USB {self.id})"


@dataclass(frozen=True)
class Stick:
    usb: Usb
    name: str
    radio: str


def known() -> dict:
    return yaml.safe_load(KNOWN.read_text(encoding="utf-8"))


def parse(text: str) -> list[Usb]:
    """
    Args:
        text: what usb-list.sh printed on the Pi.

    Returns:
        The USB devices.

    Raises:
        Stop: a line has another form.
    """
    devices = []
    for line in text.splitlines():
        fields = line.split("\t")
        if len(fields) != FIELDS:
            raise Stop(f"the Pi listed a USB device in an unknown form: {line}")
        devices.append(Usb(*fields))
    return devices


def recognise(usb: Usb) -> Stick | None:
    """
    Args:
        usb: a USB device.

    Returns:
        The radio stick it is, or None.
    """
    text = f"{usb.maker} {usb.product}".lower()
    for entry in known()["sticks"]:
        if entry["id"] == usb.id and fnmatch(text, entry["text"]):
            return Stick(usb, entry["name"], entry["radio"])
    return None


def _leader(terminal: Terminal, found: list[Stick]) -> Stick:
    good_for = known()["good_for"]
    lines = [f"{stick.name}, {stick.usb.label}" for stick in found]
    leader = found[0]
    while len(found) > 1:
        leader = found[
            terminal.choose(
                "More than one stick is in. Which one leads your network?", lines
            )
        ]
        if leader.radio == "zigbee":
            break
        terminal.tell("That one does not speak Zigbee. Please take the other one.")
    for stick in found:
        if stick is not leader:
            terminal.tell(f"Not leading, {stick.name}: {good_for[stick.radio]}")
    return leader


def _unknown(terminal: Terminal, fresh: list[Usb]) -> Stick | None:
    for usb in fresh:
        if not usb.ttys:
            terminal.tell(f"New is {usb.label}. It is no radio stick.")
            continue
        terminal.tell(
            f"New is {usb.label}. I do not know it, but it talks like a stick."
        )
        if terminal.yes("Does its box or its label say Zigbee?"):
            return Stick(usb, usb.label, "zigbee")
    return None


def _sticks(devices: list[Usb]) -> list[Stick]:
    return [stick for usb in devices if (stick := recognise(usb))]


def _pick(terminal: Terminal, now: list[Usb], before: set[Usb]) -> Stick | None:
    fresh = [usb for usb in now if usb not in before]
    if not fresh:
        terminal.tell(
            "Nothing new came. Try another USB port, and push the stick in fully.",
            "An extension cable helps too: it keeps the stick away from the Pi.",
        )
        return None
    sticks = _sticks(fresh)
    if not sticks:
        return _unknown(terminal, fresh)
    found = [*sticks, *_sticks([usb for usb in now if usb in before])]
    if any(stick.radio == "zigbee" for stick in found):
        return _leader(terminal, found)
    terminal.tell(f"{sticks[0].name}: {known()['good_for'][sticks[0].radio]}")
    return None


def find(terminal: Terminal, look: Callable[[], str]) -> Stick:
    """
    Args:
        terminal: asks the owner.
        look: lists the USB devices of the Pi.

    Returns:
        The Zigbee stick that leads.

    Raises:
        Stop: the owner gave up, or no stick came.
    """
    terminal.maybe("Pull the Zigbee stick out of the Pi if it is in. Then press Enter.")
    before = set(parse(look()))
    while True:
        terminal.maybe("Now plug the stick into the Pi. Wait 5 seconds, press Enter.")
        now = parse(look())
        stick = _pick(terminal, now, before)
        if stick is not None:
            return stick
        if not terminal.yes("Shall I look again?"):
            raise Stop("no Zigbee stick was found")
        before.intersection_update(now)
