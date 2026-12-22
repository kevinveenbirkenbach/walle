from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from scripts.setup import inventory_put

from .book import write
from .terminal import Stop

INSTANCES = ("applications", "svc-virt-incus", "services", "incus", "instances")
SIZE = re.compile(r"([0-9]+)\s*(MiB|GiB)")
MIB = {"MiB": 1, "GiB": 1024}


def build(
    access: dict[str, Any], stick: str, address: str, lan: list[dict[str, Any]]
) -> dict[str, Any]:
    """
    Args:
        access: the home section of access.yml.
        stick: the USB id of the Zigbee stick.
        address: the address of the box on the bridge of the Pi.
        lan: what the owner allowed in the home network, from the live inventory.

    Returns:
        The box as core's inventory wants it.
    """
    box = access["box"]
    network = {
        name: [
            {key: value for key, value in entry.items() if key != "reason"}
            for entry in access["network"][name]
        ]
        for name in ("proxies", "lan_egress")
    }
    return {
        "type": box["type"],
        "image": box["image"],
        "limits": dict(box["limits"]),
        "ipv4": address,
        "devices": {"hotplug": [stick], "proxy": network["proxies"]},
        "shared_directory": None,
        "autostart": box["autostart"],
        "nesting": box["nesting"]["enabled"],
        "lan_egress": [*network["lan_egress"], *lan],
        "snapshot_certificate": False,
    }


def size(value: object) -> int:
    """
    Args:
        value: a limit such as 2GiB.

    Returns:
        The number of MiB.

    Raises:
        Stop: it is written another way.
    """
    match = SIZE.fullmatch(str(value))
    if match is None:
        raise Stop(f"the memory limit {value!r} is no size such as 2GiB")
    return int(match[1]) * MIB[match[2]]


def fits(meminfo: str, limits: dict[str, int], own: str, reserve: int) -> None:
    """
    Args:
        meminfo: /proc/meminfo of the Pi.
        limits: the memory limit of each box in MiB.
        own: the name of the home box.
        reserve: MiB that stay with the Pi itself.

    Raises:
        Stop: the boxes together may take more than the Pi has.
    """
    found = re.search(r"^MemTotal:\s+([0-9]+) kB", meminfo, re.MULTILINE)
    if found is None:
        raise Stop("the Pi did not say how much memory it has")
    total = int(found[1]) // 1024
    if sum(limits.values()) + reserve <= total:
        return
    boxes = ", ".join(f"{name} {limit} MiB" for name, limit in sorted(limits.items()))
    others = {name: limit for name, limit in limits.items() if name != own} or limits
    biggest = max(others, key=others.__getitem__)
    rest = total - reserve - (sum(limits.values()) - limits[biggest])
    raise Stop(
        f"the Pi has {total} MiB, but its boxes may take more: {boxes}, "
        f"and {reserve} MiB stay with the Pi. "
        f"Set limits.memory of {biggest} to {rest // 1024}GiB or less"
    )


def put(
    path: Path, name: str, block: dict[str, Any], meminfo: str, reserve: int
) -> None:
    """
    Args:
        path: the host_vars file of the Pi.
        name: the name of the box.
        block: what build returned.
        meminfo: /proc/meminfo of the Pi.
        reserve: MiB that stay with the Pi itself.

    Raises:
        Stop: the file is missing or the memory does not fit.
    """
    if not path.exists():
        raise Stop(f"{path} is missing; run make render and make provision first")
    text = path.read_text(encoding="utf-8")
    node = YAML().load(text)
    for part in INSTANCES:
        if not isinstance(node, dict) or part not in node:
            raise Stop(f"{path} has no {'.'.join(INSTANCES)}")
        node = node[part]
    limits = {box: size(node[box]["limits"]["memory"]) for box in node}
    limits[name] = size(block["limits"]["memory"])
    fits(meminfo, limits, name, reserve)
    whole: dict[str, Any] = {name: block}
    for part in reversed(INSTANCES):
        whole = {part: whole}
    out = io.StringIO()
    YAML().dump(whole, out)
    write(path, inventory_put.put(text, out.getvalue(), (*INSTANCES, name)))
