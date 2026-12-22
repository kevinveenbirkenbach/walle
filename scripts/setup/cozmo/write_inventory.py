from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from inventory_put import put, replace_file
from read_inventory import (
    BLOCK,
    INSTANCES,
    OWNER_KEYS,
    PASSWORD,
    InventoryError,
    dig,
    read,
    service_settings,
    shaped,
)

ACCESS_LINES = """\
devices:
  wifi:
    value: {adapter}
    reason: a WiFi adapter for the robot Cozmo alone; the box reaches nothing but the robot over it
secrets:
  walle-cozmo:
    - {password}
"""


def _nested(path: tuple[str, ...], value: str) -> str:
    opened = "".join("  " * depth + key + ":\n" for depth, key in enumerate(path[:-1]))
    return f"{opened}{'  ' * (len(path) - 1)}{path[-1]}: {value}\n"


def _instance(args: argparse.Namespace, vaulted: str) -> str:
    text = args.instance.read_text(encoding="utf-8")
    keys = [*OWNER_KEYS] if args.keep_network else ["network", *OWNER_KEYS]
    lines = [f"  {name}: {json.dumps(getattr(args, name))}\n" for name in keys]
    lines += [f"  {line}\n" for line in vaulted.splitlines()]
    fragment = f"{BLOCK}:\n{''.join(lines)}"
    for key in keys if args.keep_network else [*keys, PASSWORD]:
        text = put(text, fragment, (BLOCK, key))
    return text


def _check_network(args: argparse.Namespace, vaulted: str) -> None:
    if not args.keep_network:
        shaped("network", args.network)
        if not vaulted.startswith(f"{PASSWORD}: !vault |"):
            raise InventoryError(f"stdin holds no vaulted {PASSWORD}")
        return
    for key in ("network", PASSWORD):
        dig(read(args.instance), (BLOCK, key), args.instance)
    if vaulted:
        raise InventoryError(f"stdin holds a {PASSWORD}, but the known one shall stay")


def texts(args: argparse.Namespace, vaulted: str) -> dict[Path, str]:
    """Args:
        args: the three files, the name of the box and what the owner chose.
        vaulted: the lines ansible-vault made of the password, with its key; empty when the known one stays.

    Returns:
        The new text of each file.

    Raises:
        InventoryError: a file or a choice is wrong; nothing is written then.
    """
    _check_network(args, vaulted)
    shaped("adapter", args.adapter)
    service_settings(vars(args), args.instance)
    device = (*INSTANCES, args.instance_host, "devices")
    dig(read(args.pi), device, args.pi)
    dig(read(args.access), ("devices",), args.access)
    dig(read(args.access), ("secrets",), args.access)
    dig(read(args.instance), ("applications",), args.instance)
    access = args.access.read_text(encoding="utf-8")
    lines = ACCESS_LINES.format(adapter=args.adapter, password=PASSWORD)
    for path in (("devices", "wifi"), ("secrets", "walle-cozmo")):
        access = put(access, lines, path)
    wifi = (*device, "wifi")
    return {
        args.access: access,
        args.pi: put(args.pi.read_text(encoding="utf-8"), _nested(wifi, args.adapter), wifi),
        args.instance: _instance(args, vaulted),
    }


def main(argv: list[str]) -> int:
    """Args:
        argv: the three files, the name of the box and what the owner chose; stdin holds the vaulted password.

    Returns:
        0 once every file is written, 1 when something is missing or wrong and nothing was written.
    """
    parser = argparse.ArgumentParser(description="write the lines for the robot into access.yml and the inventory")
    for name in ("--access", "--pi", "--instance"):
        parser.add_argument(name, required=True, type=Path)
    for name in ("--instance-host", "--adapter", "--quiet-from", "--quiet-to", "--timezone"):
        parser.add_argument(name, required=True)
    network = parser.add_mutually_exclusive_group(required=True)
    network.add_argument("--network")
    network.add_argument("--keep-network", action="store_true")
    args = parser.parse_args(argv)
    try:
        for target, text in texts(args, sys.stdin.read()).items():
            replace_file(target, text)
            sys.stdout.write(f"OK: {target} is written\n")
    except (InventoryError, OSError) as error:
        sys.stderr.write(f"FAIL: {error}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
