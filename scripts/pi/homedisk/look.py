import getpass

from . import attached, hardware
from .contents import (
    LUKS,
    LVM,
    frozen,
    has_open_journal,
    lvm_opened,
    mounted,
    opened,
    summary,
)
from .host import RefusedError, human, printable, raise_if_stopped, told

TRIES = 3
JOURNAL = (
    "Its journal was not replayed, so the newest files may be missing here. "
    "Do not take it for empty."
)


def say(depth, text):
    print("  " * depth + printable(text), flush=True)


def title(volume):
    label = f", label {volume['label']}" if volume["label"] else ""
    kind = told(volume["fstype"], "nothing recognisable")
    return f"{volume['path']}: {human(int(volume['size']))}, {kind}{label}"


def show_plain(volume, depth):
    """
    Args:
        volume: a device of lsblk that is not encrypted.
        depth: how far its lines are indented.
    """
    if not volume["fstype"]:
        say(depth, "empty, or encrypted without a readable header")
        return
    if volume["fstype"] == "swap":
        say(depth, "swap space, it holds no folders")
        return
    try:
        if volume["fstype"] == LVM:
            show_lvm(volume, depth)
            return
        with mounted(volume, half_too=True) as folder:
            for line in summary(folder):
                say(depth, line)
        if has_open_journal(volume):
            say(depth, JOURNAL)
    except RefusedError as error:
        say(depth, f"not opened: {error}")
        raise_if_stopped()
    except OSError as error:
        say(depth, f"damaged, the rest is unreadable: {error.strerror}")


def show_lvm(volume, depth):
    with lvm_opened(volume["path"]) as inner:
        for part in inner:
            say(depth, title(part))
            show_plain(part, depth + 1)


def show_encrypted(volume, depth):
    """
    Args:
        volume: a LUKS device of lsblk.
        depth: how far its lines are indented.
    """
    for left in range(TRIES - 1, -1, -1):
        prompt = f"Passphrase of {volume['path']} (Enter alone skips it): "
        secret = getpass.getpass(prompt).encode()
        if not secret:
            break
        with opened(volume["path"], secret) as inner:
            if inner is not None:
                say(
                    depth,
                    f"opened read-only, inside: {told(inner['fstype'], 'nothing')}",
                )
                show_plain(inner, depth)
                return
        say(depth, f"wrong passphrase, {left} tries left")
    say(depth, "stays closed, nothing was changed")


def show_volume(volume, depth):
    say(depth, title(volume))
    if volume["fstype"] != LUKS:
        show_plain(volume, depth + 1)
        return
    say(depth + 1, f"encrypted with LUKS{volume['fsver'] or ''}")
    try:
        show_encrypted(volume, depth + 1)
    except RefusedError as error:
        say(depth + 1, f"not opened: {error}")
        raise_if_stopped()


def show_disk(disk):
    """
    Args:
        disk: a disk of lsblk.
    """
    serial = told(attached.serial_of(disk), "none")
    model = attached.model_of(disk)
    print()
    say(0, f"{disk['path']}: {human(int(disk['size']))}, {model}, serial {serial}")
    say(1, f"health: {hardware.health_of(disk['path'])}")
    if any(attached.is_claimed(node["path"]) for node in attached.nodes(disk)):
        places = told(", ".join(attached.mountpoints(disk)), "not mounted")
        say(1, f"in use ({places}), so it is not opened here")
        for volume in attached.volumes(disk):
            say(1, title(volume))
        return
    with frozen(disk):
        for volume in attached.volumes(disk):
            show_volume(volume, 1)


def look():
    everything = attached.disks()
    found = [disk for disk in everything if not attached.is_system(disk)]
    print(f"{len(found)} disk(s) besides the system disk. Nothing is written to them.")
    for line in hardware.cases_of(found):
        print(line)
    for disk in found:
        try:
            show_disk(disk)
        except (RefusedError, OSError) as error:
            say(1, f"stopped answering: {error}")
            raise_if_stopped()
    serials = list(filter(None, map(attached.serial_of, everything)))
    if len(set(serials)) < len(serials):
        print("\nTwo disks report the same serial; prepare and adopt will refuse it.")
