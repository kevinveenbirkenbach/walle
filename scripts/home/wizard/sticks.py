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
        return f"{' '.join(words) or 'a device without a name'} (USB {self.id})"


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
    if len(found) == 1:
        return found[0]
    lines = [f"{stick.name}, {stick.usb.label}" for stick in found]
    chosen = terminal.choose("More than one stick is in. Which one leads your network?", lines)
    for index, stick in enumerate(found):
        if index != chosen:
            terminal.tell(f"Not leading, {stick.name}: {good_for[stick.radio]}")
    return found[chosen]


def _unknown(terminal: Terminal, fresh: list[Usb]) -> Stick | None:
    for usb in fresh:
        if not usb.ttys:
            terminal.tell(f"New is {usb.label}. It is no radio stick.")
            continue
        terminal.tell(
            f"New is {usb.label}. I do not know it, but it talks like a stick."
        )
        if terminal.yes("Does its box or its label say Zigbee?"):
            return Stick(usb, usb.product or "Zigbee stick", "zigbee")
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
        fresh = [usb for usb in now if usb not in before]
        sticks = [stick for usb in fresh if (stick := recognise(usb))]
        others = [
            stick for usb in now if usb in before and (stick := recognise(usb))
        ]
        zigbee = [s for s in [*sticks, *others] if s.radio == "zigbee"]
        if sticks and zigbee:
            leader = _leader(terminal, [*sticks, *others])
            if leader.radio == "zigbee":
                return leader
            terminal.tell("That one does not speak Zigbee. Please take the other one.")
            continue
        if sticks:
            terminal.tell(f"{sticks[0].name}: {known()['good_for'][sticks[0].radio]}")
        elif (guess := _unknown(terminal, fresh)) is not None:
            return guess
        if not fresh:
            terminal.tell(
                "Nothing new came. Try another USB port, and push the stick in fully.",
                "An extension cable helps too: it keeps the stick away from the Pi.",
            )
        if not terminal.yes("Shall I look again?"):
            raise Stop("no Zigbee stick was found")
        before = {usb for usb in now if usb not in fresh}
