import errno
import json
import os
from pathlib import Path

from .host import RefusedError, printable, run

COLUMNS = "NAME,PATH,TYPE,SIZE,MODEL,SERIAL,TRAN,FSTYPE,FSVER,LABEL,UUID,MOUNTPOINTS"
SYSTEM_FOLDERS = ("/", "/boot", "/efi", "/etc", "/home", "/usr", "/var", "[SWAP]")


def lsblk(*paths):
    """
    Args:
        paths: block devices; none means every device.

    Returns:
        The devices as nested mappings, partitions and mappings under children.
    """
    run(["udevadm", "settle"])
    output = run(["lsblk", "--json", "--bytes", "--output", COLUMNS, *paths])
    return json.loads(output)["blockdevices"]


def is_physical(name):
    return Path("/sys/block", name, "device").exists()


def disks():
    """
    Returns:
        Every physical disk with a medium, the system disk included.
    """
    return [
        disk
        for disk in lsblk()
        if disk["type"] == "disk"
        and int(disk["size"]) > 0
        and is_physical(disk["name"])
    ]


def nodes(device):
    """
    Args:
        device: a device of lsblk.

    Returns:
        The device and everything that lies on it.
    """
    found = [device]
    for child in device.get("children", []):
        found += nodes(child)
    return found


def volumes(disk):
    """
    Args:
        disk: a disk of lsblk.

    Returns:
        The partitions of the disk, or the disk itself when it has none.
    """
    parts = [child for child in disk.get("children", []) if child["type"] == "part"]
    return parts or [disk]


def mountpoints(disk):
    return [point for node in nodes(disk) for point in node["mountpoints"] if point]


def is_system(disk):
    """
    Args:
        disk: a disk of lsblk.

    Returns:
        True when the running system lives on it, boot files and swap included.
    """
    return any(
        point in SYSTEM_FOLDERS or point.startswith("/boot/")
        for point in mountpoints(disk)
    )


def serial_of(disk):
    return (disk["serial"] or "").strip()


def model_of(disk):
    """
    Args:
        disk: a disk of lsblk.

    Returns:
        What the disk calls itself, safe to print.
    """
    if disk["model"] is None:
        return "unknown model"
    return printable(disk["model"].strip())


def is_claimed(path):
    """
    Args:
        path: a block device.

    Returns:
        True when the kernel uses it, also from another mount namespace.

    Raises:
        RefusedError: the device cannot be opened for another reason.
    """
    try:
        os.close(os.open(path, os.O_RDONLY | os.O_EXCL))
    except OSError as error:
        if error.errno == errno.EBUSY:
            return True
        raise RefusedError(f"{path} cannot be read: {error.strerror}") from None
    return False
