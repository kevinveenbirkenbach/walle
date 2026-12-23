import contextlib
import os
import re
import stat
import subprocess
import time

from entries import content, in_use, look, plain

DATA_DIR = "/var/lib/docker/volumes/hermes_hermes_data/_data"
ARCHIVE_OWNER = (10000, 10000)
ROTATED = re.compile(r".*\.log\.[0-9]+", re.DOTALL)


class NotPacked(Exception):
    pass


class Waits(Exception):
    pass


def find_files(directory):
    """Args:
        directory: the folder whose files are listed.

    Returns:
        Path, size and date of every file in it.

    Raises:
        NotPacked: the folder cannot be listed.
    """
    command = ["sudo", "find", directory, "-ignore_readdir_race", "-type", "f", "-printf", "%s %T@ %p\\0"]
    done = subprocess.run(command, capture_output=True, check=False)
    if done.returncode != 0:
        raise NotPacked(f"cannot list {directory}")
    rows = [row.split(b" ", 2) for row in done.stdout.split(b"\0") if row]
    return sorted((os.fsdecode(path), int(size), float(date)) for size, date, path in rows)


def rotated_logs(age):
    now = time.time()
    files = find_files(f"{DATA_DIR}/logs")
    return [item for item in files if ROTATED.fullmatch(item[0]) and now - item[2] > age]


def checked(command, **pipes):
    done = subprocess.run(command, stderr=subprocess.PIPE, check=False, **pipes)
    if done.returncode != 0:
        said = os.fsdecode(done.stderr).strip().splitlines()
        raise NotPacked(plain(said[0]) if said else f"{command[1]} ended with {done.returncode}")


def private(path, flags):
    return os.open(path, flags, 0o600)


def pack(command, partial, names, rights):
    """Args:
        command: writes the pack to its output.
        partial: the unfinished pack, which carries this name until it is whole.
        names: bytes for the input of the command.
        rights: user, group and mode of the pack.

    Raises:
        NotPacked: the command failed or the pack cannot be read back.
    """
    with contextlib.suppress(FileNotFoundError):
        os.unlink(partial)
    user, group, mode = rights
    with open(partial, "xb", opener=private) as out:
        checked(command, stdout=out, input=names)
        os.fchown(out.fileno(), user, group)
        os.fchmod(out.fileno(), mode)
        os.fsync(out.fileno())
    with open(partial, "rb") as whole:
        checked(["sudo", "gzip", "-t"], stdin=whole)


@contextlib.contextmanager
def finished(target):
    """Args:
        target: the name of the whole pack.

    Yields:
        The name to write to. Without an error it becomes the target, and
        never in the place of a file that is already there.
    """
    partial = f"{target}.partial"
    try:
        yield partial
        os.link(partial, target)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(partial)


def free_name(path, date):
    names = (f"{path}.gz", f"{path}.{time.strftime('%Y%m%d', time.gmtime(date))}.gz")
    free = [name for name in names if not os.path.lexists(name)]
    if not free:
        raise NotPacked("a pack of this log is already there")
    return free[0]


def pack_log(path, date):
    """Args:
        path: a rotated log.
        date: when it was changed last, as the listing said.

    Raises:
        Waits: a process still works with it, so it stays for now.
        NotPacked: packing failed, the log stays as it is.
    """
    tree = look(path)
    info = tree.stamps[path]
    if not stat.S_ISREG(info.st_mode) or abs(info.st_mtime - date) > 1:
        raise Waits("changed while it was listed")
    if in_use(tree):
        raise Waits("in use by a process")
    with finished(free_name(path, info.st_mtime)) as partial:
        rights = (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode))
        pack(["sudo", "gzip", "-c", "--", path], partial, b"", rights)
        os.utime(partial, ns=(info.st_atime_ns, info.st_mtime_ns), follow_symlinks=False)
        if in_use(tree) or content(os.lstat(path)) != content(info):
            raise Waits("changed while it was packed")
    os.unlink(path)


def export_sessions(old):
    """Args:
        old: path, size and date of the sessions to export.

    Returns:
        False when an archive of today is already there.
    """
    folder = f"{DATA_DIR}/archive"
    if not os.path.lexists(folder):
        os.mkdir(folder, 0o755)
        os.chown(folder, *ARCHIVE_OWNER)
    if not stat.S_ISDIR(os.lstat(folder).st_mode):
        raise NotPacked(f"{folder} is not a folder")
    target = f"{folder}/sessions-{time.strftime('%Y%m%d', time.localtime())}.tar.gz"
    if os.path.lexists(target):
        return False
    names = b"\0".join(os.fsencode(os.path.relpath(path, "/")) for path, _, _ in old)
    with finished(target) as partial:
        pack(["sudo", "tar", "-cz", "-C", "/", "--null", "-T", "-"], partial, names, (*ARCHIVE_OWNER, 0o644))
    return True
