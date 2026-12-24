import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .attached import lsblk, nodes, refuse_replaced
from .host import (
    RefusedError,
    attempt,
    human,
    printable,
    reason_of,
    run,
    undisturbed,
)

LUKS = "crypto_LUKS"
LVM = "LVM2_member"
WRONG_PASSPHRASE = 2
CLOSE_TRIES = 3
EXT_RECOVER = 0x4
GUARDS = "ro,nosuid,nodev,noexec,noatime"
FILE_SYSTEMS = {
    "ext2": ("ext2", ""),
    "ext3": ("ext3", ",noload"),
    "ext4": ("ext4", ",noload"),
    "xfs": ("xfs", ",norecovery"),
    "btrfs": ("btrfs", ",rescue=nologreplay"),
    "ntfs": ("ntfs3", ""),
    "vfat": ("vfat", ""),
    "exfat": ("exfat", ""),
}

MAPPINGS = Path("/dev/mapper")
MOUNTS = Path("/proc/self/mounts")


@contextmanager
def frozen(disk):
    """
    Args:
        disk: a disk of lsblk that nothing uses.

    Returns:
        A context in which the kernel refuses every write to the disk.

    Raises:
        RefusedError: another disk is in its place by now.
    """
    paths = [node["path"] for node in nodes(disk)]
    with open(disk["path"], "rb"):
        refuse_replaced(disk)
        asked = {path: run(["blockdev", "--getro", path]) for path in paths}
        writable = [path for path, answer in asked.items() if answer == "0\n"]
        try:
            for path in writable:
                run(["blockdev", "--setro", path])
            yield
        finally:
            with undisturbed():
                for path in writable:
                    run(["blockdev", "--setrw", path])


@contextmanager
def opened(path, secret):
    """
    Args:
        path: an encrypted disk or partition.
        secret: its passphrase or key as bytes.

    Returns:
        A context with the read-only opened device of lsblk, or None when the
        secret does not fit.

    Raises:
        RefusedError: the device cannot be opened for another reason.
    """
    name = f"homedisk-look-{os.path.basename(path)}"
    command = ["cryptsetup", "open", "--type", "luks", "--readonly", "--key-file", "-"]
    refuse_open(MAPPINGS / name)
    try:
        with undisturbed():
            result = attempt([*command, path, name], secret)
        if result.returncode == WRONG_PASSPHRASE:
            yield None
            return
        if result.returncode != 0:
            raise RefusedError(reason_of(result))
        yield lsblk(MAPPINGS / name)[0]
    finally:
        with undisturbed():
            if (MAPPINGS / name).exists():
                close(name)


def refuse_open(mapping):
    """
    Args:
        mapping: what a disk is about to be opened as.

    Raises:
        RefusedError: somebody else opened something under this name, and it
            must not be taken for ours and closed.
    """
    if mapping.exists():
        raise RefusedError(f"{mapping} is open already; close it first")


def close(name):
    """
    Args:
        name: mapping of an opened disk. The system may start an LVM on it at
            any moment, so a busy one is tried again.

    Raises:
        RefusedError: it stays open.
    """
    for _ in range(CLOSE_TRIES):
        close_lvm(MAPPINGS / name)
        result = attempt(["cryptsetup", "close", name])
        if result.returncode == 0:
            return
    raise RefusedError(f"{MAPPINGS / name} stays open: {reason_of(result)}")


def close_lvm(path):
    """
    Args:
        path: an opened device; every LVM volume on it is stopped, and none
            that lies on another disk alone.
    """
    names = [node["name"] for node in nodes(lsblk(path)[0])[1:]]
    for name in dict.fromkeys(reversed(names)):
        run(["dmsetup", "remove", name])


@contextmanager
def lvm_opened(path):
    """
    Args:
        path: an opened device that holds LVM.

    Returns:
        A context with the read-only LVM volumes on it as devices of lsblk. A
        volume with a snapshot is made of parts, which are not shown.

    Raises:
        RefusedError: it is no whole volume group, so starting its volumes
            could change what runs on another disk.
    """
    asked = ["--options", "pv_count,vg_uuid,vg_name"]
    fields = run(["pvs", "--noheadings", *asked, path]).split()
    if len(fields) != 3:
        raise RefusedError("its LVM belongs to no volume group")
    parts, identity, group = fields
    if parts != "1":
        raise RefusedError(
            f"its LVM group {group} lies on {parts} disks or partitions, and "
            "starting it could change the others"
        )
    config = f'activation {{ read_only_volume_list = [ "{group}" ] }}'
    try:
        select = ["--select", f"vg_uuid={identity}"]
        run(["vgchange", "--activate", "y", "--config", config, *select])
        inside = nodes(lsblk(path)[0])[1:]
        whole = {node["name"]: node for node in inside if not node.get("children")}
        yield list(whole.values())
    finally:
        with undisturbed():
            close_lvm(path)


@contextmanager
def mounted(volume, half_too):
    """
    Args:
        volume: a device of lsblk with a file system.
        half_too: whether one disk of a btrfs mirror is enough.

    Returns:
        A context with the folder the file system is mounted on, read-only and
        without a journal replay.

    Raises:
        RefusedError: this command does not open that file system.
    """
    if volume["fstype"] not in FILE_SYSTEMS:
        raise RefusedError(f"this command does not open {volume['fstype']}")
    driver, option = FILE_SYSTEMS[volume["fstype"]]
    if half_too and driver == "btrfs":
        option += ",degraded"
    with tempfile.TemporaryDirectory(prefix="homedisk-", dir="/run") as folder:
        options = GUARDS + option
        try:
            with undisturbed():
                run(["mount", "-t", driver, "-o", options, volume["path"], folder])
            yield folder
        finally:
            with undisturbed():
                if folder in MOUNTS.read_text(encoding="utf-8").split():
                    run(["umount", folder])


def has_open_journal(volume):
    """
    Args:
        volume: a device of lsblk with a file system.

    Returns:
        True when changes may wait in its journal, which is never replayed.
        XFS keeps no mark that tells, so it always counts.
    """
    if volume["fstype"] in ("ext3", "ext4"):
        return bool(number_at(volume["path"], 1024 + 0x60, 4) & EXT_RECOVER)
    if volume["fstype"] == "btrfs":
        return number_at(volume["path"], 65536 + 0x60, 8) != 0
    return volume["fstype"] == "xfs"


def number_at(path, offset, width):
    with open(path, "rb") as device:
        device.seek(offset)
        return int.from_bytes(device.read(width), "little")


def folder_size(path):
    """
    Args:
        path: a folder.

    Returns:
        Its size as text, marked when a part of it could not be read.
    """
    result = attempt(["du", "--summarize", "--block-size=1", "--null", "--", path])
    counted = result.stdout.split(b"\t")[0]
    if not counted:
        return "unreadable"
    size = human(int(counted))
    return size if result.returncode == 0 else f"at least {size}, parts are unreadable"


def summary(folder):
    """
    Args:
        folder: where a file system is mounted.

    Returns:
        Lines with its free space and the size of every top folder. Files are
        counted, never named.
    """
    space = os.statvfs(folder)
    free, size = space.f_bavail * space.f_frsize, space.f_blocks * space.f_frsize
    yield f"{human(free)} free of {human(size)}"
    with os.scandir(folder) as found:
        entries = sorted(found, key=lambda entry: entry.name)
    folders = [entry for entry in entries if entry.is_dir(follow_symlinks=False)]
    for entry in folders:
        yield f"{folder_size(entry.path):>10}  {printable(entry.name)}/"
    yield f"files outside of any folder: {len(entries) - len(folders)}"
