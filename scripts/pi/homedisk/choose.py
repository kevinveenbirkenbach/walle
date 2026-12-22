import json
import os
import re
from contextlib import contextmanager

from . import attached, hardware
from .host import RefusedError, run, told

POOL_KEYS = ("source", "volatile.initial_source", "lvm.vg_name", "zfs.pool_name")
DEVICE_KEYS = ("source", "path")
NAMED = ("disk", "unix-block", "unix-char")
USB = ("usb", "unix-hotplug")
VOLUME = re.compile(
    "/dev/(mapper/(?P<escaped>([^-]|--)+)-([^-]|--)+|(?P<group>[^/]+)/[^/]+)"
)


def incus_users():
    """
    Returns:
        A pair for each pool and each device of an instance: who uses it, and
        what Incus writes down about it.

    Raises:
        RefusedError: Incus does not answer.
    """
    pools = json.loads(run(["incus", "storage", "list", "--format", "json"]))
    found = [(f"the storage pool {pool['name']}", pool["config"]) for pool in pools]
    boxes = run(["incus", "list", "--all-projects", "--format", "json"])
    for box in json.loads(boxes):
        for device in box["expanded_devices"].values():
            found.append((f"the instance {box['name']}", device))
    return found


def is_usb_given(device, usb):
    """
    Args:
        device: a USB device of an instance. Without any number it means every
            USB device.
        usb: what hardware.usb_of returned for the disk.

    Returns:
        True when the rule fits the USB device the disk hangs on.
    """
    if usb is None or device.get("subsystem") not in (None, "block"):
        return False
    rule = {key: device[key].lower() for key in hardware.USB_KEYS if device.get(key)}
    return rule.items() <= usb.items()


def group_in(path):
    """
    Args:
        path: a path Incus takes a disk from.

    Returns:
        The LVM group in it when it can be the path of an LVM volume, which is
        /dev/<group>/<volume> or /dev/mapper/<group>-<volume>, else None.
    """
    found = VOLUME.fullmatch(path)
    if found is None:
        return None
    return found["group"] or found["escaped"].replace("--", "-")


def names_given(device):
    """
    Args:
        device: what Incus writes down about a pool, or about a device that is
            no USB device.

    Returns:
        Every name of a disk in it.
    """
    kind = device.get("type")
    if kind is None:
        names = {device[key] for key in POOL_KEYS if device.get(key)}
        return names | {name.split("/")[0] for name in names}
    if kind not in NAMED:
        return set()
    names = {device[key] for key in DEVICE_KEYS if device.get(key)}
    groups = set(filter(None, map(group_in, names)))
    return names | groups | {f"{device.get('major')}:{device.get('minor')}"}


def is_given(device, names, usb):
    """
    Args:
        device: what Incus writes down about a pool or a device.
        names: what names_of returned for the disk.
        usb: what hardware.usb_of returned for it.

    Returns:
        True when it means the disk or a part of it.
    """
    if device.get("type") in USB:
        return is_usb_given(device, usb)
    given = names_given(device)
    return not names.isdisjoint(given | set(map(os.path.realpath, given)))


def volume_groups(disk):
    """
    Args:
        disk: a disk of lsblk.

    Returns:
        The names of the LVM groups on it; Incus names a pool by them.

    Raises:
        RefusedError: it holds LVM, and nothing here can read its groups.
    """
    members = [
        node["path"] for node in attached.nodes(disk) if node["fstype"] == "LVM2_member"
    ]
    if not members:
        return set()
    return set(run(["pvs", "--noheadings", "--options", "vg_name", *members]).split())


def names_of(disk):
    """
    Args:
        disk: a disk of lsblk.

    Returns:
        Every name something can address the disk or a part of it by.
    """
    names = {
        node[key]
        for node in attached.nodes(disk)
        for key in ("path", "uuid", "label", "maj:min")
        if node[key]
    }
    doors = hardware.side_doors(disk["name"], attached.BLOCK)
    return names | doors | volume_groups(disk)


def refuse_in_use(disk, users):
    """
    Args:
        disk: a disk of lsblk.
        users: what incus_users returned.

    Raises:
        RefusedError: the system, Incus or anything else uses the disk.
    """
    path = disk["path"]
    if attached.is_system(disk):
        raise RefusedError(f"{path} is the system disk")
    names, usb = names_of(disk), hardware.usb_of(disk["name"], attached.BLOCK)
    for user, device in users:
        if is_given(device, names, usb):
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
    refuse_in_use(disk, incus_users())
    return disk


@contextmanager
def chosen(serial):
    """
    Args:
        serial: what the owner typed after SERIAL=.

    Returns:
        A context with the one attached, unused disk with this serial, and a
        function that raises RefusedError once something uses it or another
        disk is in its place.
    """
    disk = choose(serial)
    with attached.held(disk) as refuse_changed:

        def refuse_taken():
            choose(serial)
            refuse_changed()

        yield disk, refuse_taken
