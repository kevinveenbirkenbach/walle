import getpass
import os
from pathlib import Path

from . import attached, home
from .choose import choose
from .contents import LUKS, frozen, mounted, opened
from .host import RefusedError, attempt, reason_of, told, undisturbed

OWNERS_KEPT = ("ext4", "xfs", "btrfs")


def encrypted_volume(disk):
    """
    Args:
        disk: a disk of lsblk.

    Returns:
        Its one encrypted partition, or the disk itself.

    Raises:
        RefusedError: it has none or more than one.
    """
    found = [node for node in attached.volumes(disk) if node["fstype"] == LUKS]
    if len(found) != 1:
        raise RefusedError(
            f"{disk['path']} has {len(found)} encrypted parts, adopt needs exactly one"
        )
    return found[0]


def refuse_twin(volume):
    """
    Args:
        volume: the encrypted part of the disk.

    Raises:
        RefusedError: another disk is a copy of it, so a start could open
            either of them.
    """
    everything = [node for disk in attached.disks() for node in attached.nodes(disk)]
    twins = [node["path"] for node in everything if node["uuid"] == volume["uuid"]]
    if len(twins) > 1:
        raise RefusedError(
            f"{' and '.join(twins)} are copies of each other; take one out first"
        )


def refuse_unfit(volume, secret):
    """
    Args:
        volume: the encrypted part of the disk.
        secret: its passphrase or key as bytes.

    Returns:
        The file system inside.

    Raises:
        RefusedError: the secret does not fit, or the content cannot be used.
    """
    with opened(volume["path"], secret) as inner:
        if inner is None:
            raise RefusedError("wrong passphrase; nothing was changed")
        if inner["fstype"] not in OWNERS_KEPT:
            raise RefusedError(
                f"inside is {told(inner['fstype'], 'nothing')}; adopt needs one of "
                f"{', '.join(OWNERS_KEPT)}, because only they keep Linux owners"
            )
        with mounted(inner) as folder:
            home.refuse_folders(Path(folder))
        return inner["fstype"]


def is_known(key, path):
    """
    Args:
        key: the file a key for this disk has.
        path: the encrypted part of the disk.

    Returns:
        True when the key is there and opens the disk, False without a key.

    Raises:
        RefusedError: the key is there and does not open the disk.
    """
    if not os.path.lexists(key):
        return False
    test = ["cryptsetup", "open", "--test-passphrase", "--key-file", str(key), path]
    if attempt(test).returncode != 0:
        raise RefusedError(
            f"{key} does not open {path}, so it may be the only key of another disk "
            "with the same UUID; move it to a safe place first"
        )
    return True


def add_key(identity, path, secret):
    """
    Args:
        identity: UUID of the encrypted part.
        path: the encrypted part of the disk.
        secret: its passphrase as bytes.

    Raises:
        RefusedError: the disk does not take a new key.
    """
    with undisturbed():
        fresh = home.new_key(identity)
        adding = ["cryptsetup", "luksAddKey", "--batch-mode", *home.KEY_COST]
        result = attempt([*adding, "--key-file", "-", path, str(fresh)], secret)
        if result.returncode != 0:
            fresh.unlink()
            raise RefusedError(f"{path} takes no new key: {reason_of(result)}")
        home.keep_key(fresh)


def adopt(serial, owner, admin):
    """
    Args:
        serial: what the owner typed after SERIAL=.
        owner: user id of the box's root on this computer.
        admin: login that copies media to the disk.
    """
    disk = choose(serial)
    with attached.held(disk) as refuse_changed:
        volume = encrypted_volume(disk)
        path, identity = volume["path"], volume["uuid"]
        key = home.key_of(identity)
        refuse_twin(volume)
        known = is_known(key, path)
        word = "has" if known else "gets"
        print(f"Its content stays. This computer {word} its own key.")
        secret = key.read_bytes() if known else ask(path)
        refuse_changed()
        refuse_twin(volume)
        with frozen(disk):
            fstype = refuse_unfit(volume, secret)
        if not known:
            add_key(identity, path, secret)
    home.finish(identity, fstype, owner, admin)


def ask(path):
    return getpass.getpass(f"Passphrase of {path}: ").encode()
