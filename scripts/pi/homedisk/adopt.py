import getpass
from pathlib import Path

from . import attached, home
from .choose import choose
from .contents import LUKS, frozen, mounted, opened
from .host import RefusedError, attempt, run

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
                f"inside is {inner['fstype'] or 'nothing'}; adopt needs one of "
                f"{', '.join(OWNERS_KEPT)}, because only they keep Linux owners"
            )
        with mounted(inner) as folder:
            refuse_folders(Path(folder))
        return inner["fstype"]


def refuse_folders(root):
    """
    Args:
        root: where the disk is mounted, read-only.

    Raises:
        RefusedError: one of our names is taken by something else, or the box
            would see more than the media folders.
    """
    shared = root / "shared"
    for path in (root / "backup", shared, *(shared / kind for kind in home.KINDS)):
        refuse_no_folder(path)
    names = {path.name for path in shared.iterdir()} if shared.exists() else set()
    others = len(names.difference(home.KINDS))
    if others:
        raise RefusedError(
            f"the disk has a folder shared with {others} other things in it, "
            "which the box would see; rename that folder first"
        )
    for kind in sorted(names):
        if any((shared / kind).iterdir()):
            print(f"The box will see what is in shared/{kind} already.")


def refuse_no_folder(path):
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise RefusedError(f"{path.name} on the disk is no folder; rename it first")


def adopt(serial, owner, admin):
    """
    Args:
        serial: what the owner typed after SERIAL=.
        owner: user id of the box's root on this computer.
        admin: login that copies media to the disk.
    """
    disk = choose(serial)
    volume = encrypted_volume(disk)
    refuse_twin(volume)
    path, identity = volume["path"], volume["uuid"]
    key = home.key_of(identity)
    test = ["cryptsetup", "open", "--test-passphrase", "--key-file", str(key), path]
    known = key.exists() and attempt(test).returncode == 0
    print(
        "Its content stays. This computer", "has" if known else "gets", "its own key."
    )
    secret = key.read_bytes() if known else ask(path)
    with frozen(disk):
        fstype = refuse_unfit(volume, secret)
    if not known:
        key = home.write_key(identity)
        adding = ["cryptsetup", "luksAddKey", "--batch-mode", *home.KEY_COST]
        run([*adding, "--key-file", "-", path, str(key)], secret)
    home.finish(identity, fstype, owner, admin)


def ask(path):
    return getpass.getpass(f"Passphrase of {path}: ").encode()
