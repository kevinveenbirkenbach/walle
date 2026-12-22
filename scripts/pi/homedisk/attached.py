import errno
import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path

from .host import RefusedError, run, told

COLUMNS = (
    "NAME,PATH,MAJ:MIN,TYPE,SIZE,MODEL,SERIAL,TRAN,FSTYPE,FSVER,LABEL,UUID,MOUNTPOINTS"
)
BLOCK = Path("/sys/block")
EDGE = 1024**2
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
    return (BLOCK / name / "device").exists()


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
    return parts if parts else [disk]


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
    return told(disk["model"], "unknown model")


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


def edges(path, size):
    """
    Args:
        path: a disk or partition.
        size: its size in bytes.

    Returns:
        A checksum of its first and last MiB, read anew from the disk. Every
        encryption, partition table and file system leaves its mark there. A
        part that cannot be read counts as a mark, too.
    """
    run(["blockdev", "--flushbufs", path])
    found = hashlib.sha256()
    with open(path, "rb") as device:
        for start in (0, max(0, size - EDGE)):
            device.seek(start)
            try:
                found.update(device.read(EDGE))
            except OSError as error:
                found.update(f"unreadable: {error.errno}".encode())
    return found.hexdigest()


def refuse_replaced(disk):
    """
    Args:
        disk: a disk of lsblk, whose file is kept open.

    Raises:
        RefusedError: lsblk says something else about it by now.
    """
    try:
        now = lsblk(disk["path"])
    except RefusedError:
        now = []
    if now != [disk]:
        raise RefusedError(
            f"{disk['path']} is gone or not as it was a moment ago; nothing was "
            "changed, run it again"
        )


def fingerprint(disk):
    """
    Args:
        disk: a disk of lsblk.

    Returns:
        The number the kernel gives to each disk and medium only once, and the
        edges of the disk and its partitions.
    """
    number = (BLOCK / disk["name"] / "diskseq").read_text(encoding="utf-8")
    return number, [edges(node["path"], int(node["size"])) for node in nodes(disk)]


@contextmanager
def held(disk):
    """
    Args:
        disk: a disk of lsblk, as its owner is shown it.

    Returns:
        A context with a function that raises RefusedError once another disk or
        other content is in its place. While the file is open, a new USB disk
        gets another name; a new card in the same reader does not.

    Raises:
        RefusedError: it is not the disk of lsblk any more.
    """
    with open(disk["path"], "rb"):
        before = fingerprint(disk)

        def refuse_changed():
            refuse_replaced(disk)
            if fingerprint(disk) != before:
                raise RefusedError(
                    f"{disk['path']} is another disk now, or has other content; "
                    "nothing was changed"
                )

        refuse_replaced(disk)
        yield refuse_changed
