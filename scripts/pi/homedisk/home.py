import grp
import json
import os
import pwd
import re
import secrets
import stat
from pathlib import Path
from string import Template

from .host import RefusedError, attempt, human, run, undisturbed

MAPPER = Path("/dev/mapper/homedisk")
MOUNT = Path("/srv/homedisk")
KEYS = Path("/etc/homedisk")
UNITS = Path("/etc/systemd/system")
MOUNT_UNIT = "srv-homedisk.mount"
UNLOCK_UNIT = "homedisk-unlock.service"
MARK = "[X-Homedisk]"
PASS_ONLY = 0o710
UUID = re.compile("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
KINDS = ("films", "music", "games", "photos")
ACLS = ("system.posix_acl_access", "system.posix_acl_default")
KEY_COST = ["--pbkdf", "pbkdf2", "--pbkdf-force-iterations", "1000"]


def refuse_unready():
    """
    Raises:
        RefusedError: a home disk is in use already, or something on the
            system disk is in the way of the key, the units or the folders.
    """
    if MAPPER.exists() or MOUNT.is_mount():
        raise RefusedError(
            "a home disk is open already, and there is one home for films; "
            "docs/household/disk.md says how to change it"
        )
    refuse_key_place()
    for unit in (UNLOCK_UNIT, MOUNT_UNIT):
        refuse_foreign_unit(UNITS / unit)
    refuse_fallback()


def refuse_untrusted(folder):
    """
    Args:
        folder: a folder on the system disk.

    Raises:
        RefusedError: it is a link or no folder, or others than root change it.
    """
    about = folder.lstat()
    if (
        not stat.S_ISDIR(about.st_mode)
        or about.st_uid != os.geteuid()
        or about.st_mode & 0o022
    ):
        raise RefusedError(
            f"{folder} is not a plain folder that only root can change; "
            "look what it is and move it away first"
        )


def refuse_key_place():
    """
    Raises:
        RefusedError: the key would not lie on an encrypted disk.
    """
    place = KEYS.parent
    if os.path.lexists(KEYS):
        refuse_untrusted(KEYS)
        place = KEYS
    source = run(["findmnt", "-nvo", "SOURCE", "--target", str(place)]).strip()
    if "crypt" not in run(["lsblk", "-nso", "TYPE", source]).split():
        raise RefusedError(f"{place} is not encrypted, so the key would lie there open")


def refuse_fallback():
    """
    Raises:
        RefusedError: while the disk is missing, the box would see something
            of the system disk in its place.
    """
    for folder, expected in ((MOUNT, {"shared"}), (MOUNT / "shared", set())):
        if not os.path.lexists(folder):
            return
        refuse_untrusted(folder)
        if {path.name for path in folder.iterdir()} - expected:
            raise RefusedError(
                f"{folder} on the system disk is not empty; the disk would hide what "
                "is in it, and the box could see it without the disk; move it away first"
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


def store(path, content, mode):
    """
    Args:
        path: a file that is not there yet.
        content: its bytes, which are on the disk when this returns.
        mode: who may read and write it.
    """
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(handle, "wb") as file:
        os.fchmod(file.fileno(), mode)
        file.write(content)
        file.flush()
        os.fsync(file.fileno())


def new_key(uuid):
    """
    Args:
        uuid: UUID of the encrypted disk the key opens.

    Returns:
        A file with a new random key, readable by root only. It counts only
        after keep_key; one that an interrupted run left behind is replaced.
    """
    KEYS.mkdir(mode=0o700, exist_ok=True)
    fresh = key_of(uuid).with_suffix(".new")
    fresh.unlink(missing_ok=True)
    store(fresh, secrets.token_bytes(64), 0o400)
    return fresh


def keep_key(fresh):
    """
    Args:
        fresh: what new_key returned, once the disk opens with it.

    Returns:
        The file of the key from now on.

    Raises:
        FileExistsError: there is one already, which is never replaced.
    """
    key = fresh.with_suffix(".key")
    os.link(fresh, key)
    fresh.unlink()
    return key


def close():
    attempt(["systemctl", "disable", MOUNT_UNIT])
    attempt(["systemctl", "stop", MOUNT_UNIT, UNLOCK_UNIT])


def is_foreign(unit):
    """
    Args:
        unit: a unit file.

    Returns:
        True when it is there and was not written by these commands.
    """
    if unit.is_symlink():
        return True
    if not unit.exists():
        return False
    return MARK not in unit.read_text(encoding="utf-8", errors="replace").splitlines()


def refuse_foreign_unit(unit):
    if is_foreign(unit):
        raise RefusedError(
            f"{unit} was not written by this command; look what it is for and move "
            "it away first"
        )


def write_units(uuid, fstype):
    """
    Args:
        uuid: UUID of the encrypted disk.
        fstype: file system inside it.

    Raises:
        RefusedError: a unit file of somebody else has the same name.
    """
    escape = ["systemd-escape", "--path", "--suffix=device"]
    key = key_of(uuid)
    device = run([*escape, f"/dev/disk/by-uuid/{uuid}"]).strip()
    values = {"device": device, "uuid": uuid, "fstype": fstype, "key": key}
    targets = {
        UNLOCK_UNIT: UNITS / UNLOCK_UNIT,
        MOUNT_UNIT: UNITS / MOUNT_UNIT,
        "wait.conf": UNITS / f"{device}.d" / "homedisk.conf",
    }
    for target in targets.values():
        refuse_foreign_unit(target)
    close()
    for old in UNITS.glob("*.device.d/homedisk.conf"):
        if not is_foreign(old):
            old.unlink()
    for name, target in targets.items():
        template = Path(__file__).parent / "units" / name
        target.parent.mkdir(exist_ok=True)
        text = Template(template.read_text(encoding="utf-8")).substitute(values)
        fresh = target.with_suffix(".new")
        fresh.unlink(missing_ok=True)
        store(fresh, text.encode(), 0o644)
        fresh.replace(target)
    run(["systemctl", "daemon-reload"])


def start():
    """
    Raises:
        RefusedError: the disk does not open and mount the way it will at boot.
    """
    refuse_fallback()
    (MOUNT / "shared").mkdir(mode=0o755, parents=True, exist_ok=True)
    run(["udevadm", "settle"])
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
            "folders, and the box would see it; docs/household/disk.md says how to move it"
        )


def refuse_no_folder(path):
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise RefusedError(f"{path.name} on the disk is no folder; rename it first")


def top_rights(about, group):
    """
    Args:
        about: what stat says about the top folder of the disk.
        group: group of the login that copies media to the disk.

    Returns:
        Its group and mode from now on. Whoever could not pass it before still
        cannot; only that login gets a way through to the media.
    """
    if about.st_mode & 0o011 == 0o011:
        return about.st_gid, about.st_mode & 0o755
    return group, PASS_ONLY


def drop_acls(folder):
    """
    Args:
        folder: a folder whose mode alone decides from now on. With an ACL the
            mode would let in whoever the ACL names, and new files inherit it.
    """
    for name in {*ACLS}.intersection(os.listxattr(folder)):
        os.removexattr(folder, name)


def make_folders(owner, admin):
    """
    Args:
        owner: user id of the box's root on this computer.
        admin: login that copies media to the disk.
    """
    group = grp.getgrgid(pwd.getpwnam(admin).pw_gid).gr_gid
    top_group, top_mode = top_rights(MOUNT.stat(), group)
    shared, backup = MOUNT / "shared", MOUNT / "backup"
    for folder, uid, gid, mode in (
        (MOUNT, 0, top_group, top_mode),
        (shared, 0, 0, 0o755),
        *((shared / kind, owner, group, 0o2775) for kind in KINDS),
        (backup, 0, 0, 0o700),
    ):
        folder.mkdir(exist_ok=True)
        if folder != MOUNT or top_mode == PASS_ONLY:
            drop_acls(folder)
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
        os.sync()
        run(["systemctl", "enable", MOUNT_UNIT])
    except (RefusedError, OSError, KeyboardInterrupt):
        with undisturbed():
            close()
        raise
    for kind in KINDS:
        if any((MOUNT / "shared" / kind).iterdir()):
            print(f"The box will see what is in shared/{kind} already.")
    os.sync()
    space = os.statvfs(MOUNT)
    print(f"Ready: {human(space.f_bavail * space.f_frsize)} free at {MOUNT}.")
    print("It opens by itself after the system disk is unlocked.")
