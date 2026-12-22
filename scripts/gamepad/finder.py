from __future__ import annotations

import re
from dataclasses import dataclass

USB_ID = re.compile(r"[0-9a-f]{4}:[0-9a-f]{4}")
UNSAFE = re.compile(r"[^A-Za-z0-9 ._()+-]+")
NAME_LIMIT = 60
WORD = 64
FIRST_BUTTON = 0x120
LAST_BUTTON = 0x13F
BUTTONS = ((1 << (LAST_BUTTON - FIRST_BUTTON + 1)) - 1) << FIRST_BUTTON


class LookError(Exception):
    pass


@dataclass(frozen=True)
class Device:
    port: str
    usb_id: str
    name: str
    has_buttons: bool


def _has_buttons(listing: str) -> bool:
    keys = 0
    for word in listing.split():
        keys = keys << WORD | int(word, 16)
    return bool(keys & BUTTONS)


def _name(text: str) -> str:
    name = " ".join(UNSAFE.sub(" ", text).split())[:NAME_LIMIT].strip()
    return name if name else "without a name"


def _read(line: str, found: dict[str, Device]) -> Device:
    kind, _, rest_of_line = line.partition("\t")
    port, *rest = rest_of_line.split("\t")
    if kind == "device" and len(rest) == 2 and USB_ID.fullmatch(rest[0]):
        return Device(port, rest[0], _name(rest[1]), has_buttons=False)
    if kind == "keys" and len(rest) == 1 and port in found:
        known = found[port]
        return Device(port, known.usb_id, known.name, known.has_buttons or _has_buttons(rest[0]))
    raise LookError(f"the list of USB devices holds an unknown line: {line!r}")


def parse(text: str) -> list[Device]:
    """Args:
        text: what look.sh printed.

    Returns:
        Every USB device of the machine.

    Raises:
        LookError: the text is cut off or holds something else.
    """
    lines = text.removesuffix("\n").split("\n")
    if lines[-1] != "end":
        raise LookError("the list of USB devices is cut off; is the connection to the Pi stable?")
    found: dict[str, Device] = {}
    for line in lines[:-1]:
        device = _read(line, found)
        found[device.port] = device
    return list(found.values())


def appeared(before: list[Device], after: list[Device]) -> list[Device]:
    """Args:
        before: the devices before the owner plugged the gamepad in.
        after: the devices now.

    Returns:
        What is new, gamepads first. A device that came back under another id is new.
    """
    known = {(device.port, device.usb_id, device.has_buttons) for device in before}
    new = [device for device in after if (device.port, device.usb_id, device.has_buttons) not in known]
    return sorted(new, key=lambda device: not device.has_buttons)
