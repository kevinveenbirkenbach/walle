import grp
import json
import os
import pwd
import re
import secrets
from pathlib import Path
from string import Template

from .host import RefusedError, attempt, human, run, undisturbed

MAPPER = Path("/dev/mapper/homedisk")
MOUNT = Path("/srv/homedisk")
KEYS = Path("/etc/homedisk")
UNITS = Path("/etc/systemd/system")
MOUNT_UNIT = "srv-homedisk.mount"
UNLOCK_UNIT = "homedisk-unlock.service"
UUID = re.compile("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
KINDS = ("films", "music", "games", "photos")
KEY_COST = ["--pbkdf", "pbkdf2", "--pbkdf-force-iterations", "1000"]


def refuse_unready():
    """
    Raises:
        RefusedError: a home disk is in use already, or the system disk that
            would hold the key is not encrypted.
    """
    if MAPPER.exists() or MOUNT.is_mount():
        raise RefusedError(
            "a home disk is open already, and there is one home for films; "
            "docs/guide/disk.md says how to change it"
        )
    source = run(["findmnt", "-nvo", "SOURCE", "--target", "/etc"]).strip()
    if "crypt" not in run(["lsblk", "-nso", "TYPE", source]).split():
        raise RefusedError(
            "the system disk is not encrypted, so the key would lie there in the open"
        )


def box_root(box, project):
    """
    Args:
        box: Incus instance that gets shared/.
        project: its Incus project.

    Returns:
        The user id root of the box has on this computer.

    Raises:
        RefusedError: the box does not exist or is not unprivileged.
    """
    state = json.loads(
        run(["incus", "query", f"/1.0/instances/{box}?project={project}"])
    )
    shifts = state["config"].get("volatile.idmap.next")
    for entry in json.loads(shifts) if shifts else ():
        if entry["Isuid"] and entry["Nsid"] == 0:
            return entry["Hostid"]
    raise RefusedError(
        f"Incus names no shifted user ids for {box}; is it unprivileged?"
    )


def key_of(uuid):
    """
    Args:
        uuid: UUID of the encrypted disk, as its header says.

    Returns:
        The file of its key.

    Raises:
        RefusedError: the header holds other text, which must not become a path.
    """
    if uuid is None or not UUID.fullmatch(uuid):
        raise RefusedError("the header of the disk holds no valid UUID")
    return KEYS / f"{uuid}.key"


def write_key(uuid):
    """
    Args:
        uuid: UUID of the encrypted disk the key opens.

    Returns:
        The file with a new random key, readable by root only.
    """
    KEYS.mkdir(mode=0o700, exist_ok=True)
    key = key_of(uuid)
    key.unlink(missing_ok=True)
    handle = os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(handle, "wb") as file:
        file.write(secrets.token_bytes(64))
        file.flush()
        os.fsync(file.fileno())
    return key


def close():
    attempt(["systemctl", "disable", MOUNT_UNIT])
    attempt(["systemctl", "stop", MOUNT_UNIT, UNLOCK_UNIT])


def write_units(uuid, fstype):
    """
    Args:
        uuid: UUID of the encrypted disk.
        fstype: file system inside it.
    """
    escape = ["systemd-escape", "--path", "--suffix=device"]
    key = key_of(uuid)
    device = run([*escape, f"/dev/disk/by-uuid/{uuid}"]).strip()
    values = {"device": device, "uuid": uuid, "fstype": fstype, "key": key}
    close()
    for old in UNITS.glob("*.device.d/homedisk.conf"):
        old.unlink()
    targets = {
        UNLOCK_UNIT: UNITS / UNLOCK_UNIT,
        MOUNT_UNIT: UNITS / MOUNT_UNIT,
        "wait.conf": UNITS / f"{device}.d" / "homedisk.conf",
    }
    for name, target in targets.items():
        template = Path(__file__).parent / "units" / name
        target.parent.mkdir(exist_ok=True)
        text = Template(template.read_text(encoding="utf-8")).substitute(values)
        target.write_text(text, encoding="utf-8")
        target.chmod(0o644)
    run(["systemctl", "daemon-reload"])


def start():
    """
    Raises:
        RefusedError: the disk does not open and mount the way it will at boot.
    """
    (MOUNT / "shared").mkdir(mode=0o755, parents=True, exist_ok=True)
    run(["udevadm", "settle"])
    run(["systemctl", "enable", MOUNT_UNIT])
    run(["systemctl", "start", MOUNT_UNIT])
    if not MOUNT.is_mount():
        raise RefusedError(f"{MOUNT} is not mounted; see journalctl -u {MOUNT_UNIT}")


def refuse_folders(root):
    """
    Args:
        root: where the disk is mounted.

    Raises:
        RefusedError: one of our names is taken by something else, or the box
            would see more than the media folders.
    """
    shared = root / "shared"
    for path in (root / "backup", shared, *(shared / kind for kind in KINDS)):
        refuse_no_folder(path)
    names = {path.name for path in shared.iterdir()} if shared.exists() else set()
    others = len(names.difference(KINDS))
    if others:
        raise RefusedError(
            f"the folder shared on the disk holds {others} more than the media "
            "folders, and the box would see it; docs/guide/disk.md says how to move it"
        )


def refuse_no_folder(path):
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise RefusedError(f"{path.name} on the disk is no folder; rename it first")


def make_folders(owner, admin):
    """
    Args:
        owner: user id of the box's root on this computer.
        admin: login that copies media to the disk.
    """
    group = grp.getgrgid(pwd.getpwnam(admin).pw_gid).gr_gid
    shared, backup = MOUNT / "shared", MOUNT / "backup"
    for folder, uid, gid, mode in (
        (MOUNT, 0, 0, 0o755),
        (shared, 0, 0, 0o755),
        *((shared / kind, owner, group, 0o2775) for kind in KINDS),
        (backup, 0, 0, 0o700),
    ):
        folder.mkdir(exist_ok=True)
        os.chown(folder, uid, gid)
        folder.chmod(mode)


def finish(uuid, fstype, owner, admin):
    """
    Args:
        uuid: UUID of the encrypted disk.
        fstype: file system inside it.
        owner: user id of the box's root on this computer.
        admin: login that copies media to the disk.

    Raises:
        RefusedError: the disk does not open, or its journal brought back
            folders that nobody saw before.
    """
    write_units(uuid, fstype)
    try:
        start()
        refuse_folders(MOUNT)
        make_folders(owner, admin)
    except (RefusedError, OSError, KeyboardInterrupt):
        with undisturbed():
            close()
        raise
    for kind in KINDS:
        if any((MOUNT / "shared" / kind).iterdir()):
            print(f"The box will see what is in shared/{kind} already.")
    space = os.statvfs(MOUNT)
    print(f"Ready: {human(space.f_bavail * space.f_frsize)} free at {MOUNT}.")
    print("It opens by itself after the system disk is unlocked.")
