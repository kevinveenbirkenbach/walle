from __future__ import annotations

import argparse
import sys
from pathlib import Path

from scripts.household.gamepad.entry import EntryError, allow, pass_on, replace
from scripts.household.gamepad.finder import USB_ID, LookError, appeared, parse

FOUND, FAILED, NOTHING_NEW, NO_GAMEPAD = 0, 1, 3, 4


def find(before: Path, now: Path) -> int:
    """Args:
        before: the devices before the owner plugged the gamepad in.
        now: the devices at this moment.

    Returns:
        0 with the id and the name of the gamepad printed, 3 when nothing is new, 4 when the new devices have no gamepad buttons.
    """
    new = appeared(parse(before.read_text(encoding="utf-8")), parse(now.read_text(encoding="utf-8")))
    if not new:
        return NOTHING_NEW
    pads = [device for device in new if device.has_buttons]
    for device in pads or new:
        sys.stdout.write(f"{device.usb_id}\t{device.name}\n")
    return FOUND if pads else NO_GAMEPAD


def enter(access: Path, host_vars: Path, instance: str, gamepad: list[str]) -> int:
    """Args:
        access: access.yml.
        host_vars: the host_vars of the Pi.
        instance: the name of the box.
        gamepad: the id and the name.

    Returns:
        0 when both files hold the gamepad.

    Raises:
        EntryError: one of the files is missing or has an unknown layout; then neither is changed.
    """
    usb_id, name = gamepad
    if not USB_ID.fullmatch(usb_id):
        raise EntryError(f"{usb_id} is no USB id")
    texts = {}
    for path in (access, host_vars):
        if not path.is_file():
            raise EntryError(f"the file {path} is missing")
        texts[path] = path.read_text(encoding="utf-8")
    wanted = {access: allow(texts[access], usb_id, name), host_vars: pass_on(texts[host_vars], instance, usb_id, str(host_vars))}
    for path, text in wanted.items():
        if text == texts[path]:
            sys.stdout.write(f"{path} knows {usb_id} already\n")
            continue
        replace(path, text)
        sys.stdout.write(f"{path} now lists {usb_id}\n")
    return FOUND


def main(argv: list[str]) -> int:
    """Args:
        argv: find <before> <now>, or enter <access.yml> <host_vars> <instance> <id> <name>.

    Returns:
        The status of the command, 1 when it failed.
    """
    parser = argparse.ArgumentParser(prog="gamepad")
    commands = parser.add_subparsers(dest="command", required=True)
    look = commands.add_parser("find")
    look.add_argument("before", type=Path)
    look.add_argument("now", type=Path)
    put_in = commands.add_parser("enter")
    put_in.add_argument("access", type=Path)
    put_in.add_argument("host_vars", type=Path)
    put_in.add_argument("instance")
    put_in.add_argument("gamepad", nargs=2)
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "find":
            return find(arguments.before, arguments.now)
        return enter(arguments.access, arguments.host_vars, arguments.instance, arguments.gamepad)
    except (EntryError, LookError, OSError) as error:
        sys.stderr.write(f"FAIL: {error}\n")
        return FAILED


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
