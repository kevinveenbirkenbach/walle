from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from scripts.setup.inventory_put import put

INSTANCES = ("applications", "svc-virt-incus", "services", "incus", "instances")
HOTPLUG = re.compile(r"  hotplug:[ ]*(\[[ ]*\])?[ ]*")


class EntryError(Exception):
    pass


def _load(text: str) -> dict:
    data = YAML(typ="rt").load(text)
    if not isinstance(data, dict):
        raise EntryError("the file holds no settings")
    return data


def _dig(data: object, path: tuple[str, ...], source: str) -> object:
    for depth, part in enumerate(path, start=1):
        if not isinstance(data, dict) or part not in data:
            raise EntryError(f"{'.'.join(path[:depth])} is missing in {source}")
        data = data[part]
    return data


def allow(text: str, usb_id: str, name: str) -> str:
    """Args:
        text: access.yml.
        usb_id: vendor and product of the gamepad.
        name: what the gamepad calls itself.

    Returns:
        access.yml with the gamepad under devices.hotplug, the same text when it is there already.

    Raises:
        EntryError: devices.hotplug is missing or written in an unknown way.
    """
    known = _dig(_load(text), ("devices", "hotplug"), "access.yml") or []
    if usb_id in [entry["id"] for entry in known]:
        return text
    lines = text.splitlines(keepends=True)
    start = next((index for index, line in enumerate(lines) if HOTPLUG.fullmatch(line.rstrip("\n"))), None)
    if start is None:
        raise EntryError("devices.hotplug in access.yml is no plain list with one entry per line")
    end = start + 1
    while end < len(lines) and lines[end].startswith("    "):
        end += 1
    lines[start] = "  hotplug:\n"
    reason = f"gamepad {name} for the games on the projector; reaches the box whenever it is plugged in"
    lines[end:end] = [f"    - id: {usb_id}\n", f"      reason: {reason}\n"]
    changed = "".join(lines)
    if _dig(_load(changed), ("devices", "hotplug"), "access.yml") != [*known, {"id": usb_id, "reason": reason}]:
        raise EntryError("devices.hotplug in access.yml is written in a way this program does not know; add the gamepad by hand")
    return changed


def pass_on(text: str, instance: str, usb_id: str, source: str) -> str:
    """Args:
        text: the host_vars of the Pi.
        instance: the name of the box.
        usb_id: vendor and product of the gamepad.
        source: the path of the host_vars, for messages.

    Returns:
        The host_vars with the gamepad in the hotplug list of the box, the same text when it is there already.

    Raises:
        EntryError: the box or its devices are missing, or the list is written in an unknown way.
    """
    path = (*INSTANCES, instance, "devices")
    devices = _dig(_load(text), path, source)
    known = list(devices.get("hotplug") or []) if isinstance(devices, dict) else []
    if usb_id in known:
        return text
    fragment = f"hotplug: {json.dumps([*known, usb_id])}\n"
    for part in reversed(path):
        fragment = f"{part}:\n" + "".join(f"  {line}\n" for line in fragment.splitlines())
    changed = put(text, fragment, (*path, "hotplug"))
    try:
        listed = _dig(_load(changed), (*path, "hotplug"), source)
    except YAMLError:
        listed = None
    if listed != [*known, usb_id]:
        raise EntryError(f"the hotplug list of {instance} in {source} is written in a way this program does not know; add the gamepad by hand")
    return changed


def replace(path: Path, text: str) -> None:
    """Args:
        path: an existing file, replaced by rename with its mode kept.
        text: the new content.
    """
    handle, draft = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        os.chmod(draft, path.stat().st_mode & 0o777)
        os.replace(draft, path)
    except BaseException:
        os.unlink(draft)
        raise
