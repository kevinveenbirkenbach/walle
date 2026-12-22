import json
import os
import shutil

from . import attached
from .host import RefusedError, run, told

INCUS_DISKS = ("disk", "unix-block")


def incus_sources():
    """
    Returns:
        Every place Incus takes storage from, as pool or instance name by path,
        UUID or label.

    Raises:
        RefusedError: Incus does not answer.
    """
    sources = {}
    for pool in json.loads(run(["incus", "storage", "list", "--format", "json"])):
        for key in ("source", "volatile.initial_source"):
            sources[pool["config"].get(key)] = f"the storage pool {pool['name']}"
    boxes = run(["incus", "list", "--all-projects", "--format", "json"])
    for box in json.loads(boxes):
        for device in box["expanded_devices"].values():
            if device["type"] in INCUS_DISKS:
                for key in ("source", "path"):
                    sources[device.get(key)] = f"the instance {box['name']}"
    return {source: user for source, user in sources.items() if source}


def volume_groups(disk):
    """
    Args:
        disk: a disk of lsblk.

    Returns:
        The names of the LVM groups on it; Incus names a pool by them.
    """
    members = [
        node["path"] for node in attached.nodes(disk) if node["fstype"] == "LVM2_member"
    ]
    if not members or not shutil.which("pvs"):
        return set()
    return set(run(["pvs", "--noheadings", "--options", "vg_name", *members]).split())


def names_of(disk):
    """
    Args:
        disk: a disk of lsblk.

    Returns:
        Every name something can address the disk or a part of it by.
    """
    return volume_groups(disk) | {
        node[key]
        for node in attached.nodes(disk)
        for key in ("path", "uuid", "label")
        if node[key]
    }


def refuse_in_use(disk, sources):
    """
    Args:
        disk: a disk of lsblk.
        sources: what incus_sources returned.

    Raises:
        RefusedError: the system, Incus or anything else uses the disk.
    """
    path = disk["path"]
    if attached.is_system(disk):
        raise RefusedError(f"{path} is the system disk")
    names = names_of(disk)
    for source, user in sources.items():
        if source in names or os.path.realpath(source) in names:
            raise RefusedError(f"{path} is in use by Incus, by {user}")
    places = attached.mountpoints(disk)
    if places:
        raise RefusedError(f"{path} is mounted at {', '.join(places)}")
    for node in attached.nodes(disk):
        if node["type"] not in ("disk", "part") or attached.is_claimed(node["path"]):
            raise RefusedError(f"{path} is in use: {node['path']} is open")


def by_serial(serial, disks):
    """
    Args:
        serial: what the owner typed after SERIAL=.
        disks: every physical disk of lsblk.

    Returns:
        The one disk with this serial.

    Raises:
        RefusedError: the serial is missing, unknown or not unique.
    """
    known = ", ".join(told(attached.serial_of(disk), "none") for disk in disks)
    if not serial:
        raise RefusedError("SERIAL is missing; make disk-look shows it per disk")
    matches = [disk for disk in disks if attached.serial_of(disk) == serial]
    if not matches:
        raise RefusedError(f"no disk has the serial {serial}; attached are: {known}")
    if len(matches) > 1:
        paths = " and ".join(disk["path"] for disk in matches)
        raise RefusedError(
            f"{paths} report the same serial {serial}; take out the one you do not mean"
        )
    return matches[0]


def choose(serial):
    """
    Args:
        serial: what the owner typed after SERIAL=.

    Returns:
        The one attached, unused disk with this serial.

    Raises:
        RefusedError: there is no such disk or something uses it.
    """
    disk = by_serial(serial, attached.disks())
    refuse_in_use(disk, incus_sources())
    return disk
