import contextlib
import os
import re
import stat
import subprocess
import time

from entries import PATIENCE, content, in_use, look, plain, put_back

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
    command = ["sudo", *PATIENCE, "find", directory, "-ignore_readdir_race", "-type", "f", "-printf", "%s %T@ %p\\0"]
    done = subprocess.run(command, capture_output=True, check=False)
    if done.returncode != 0:
        raise NotPacked(f"cannot list {directory}")
    rows = [row.split(b" ", 2) for row in done.stdout.split(b"\0") if row]
    return sorted((os.fsdecode(path), int(size), float(date)) for size, date, path in rows)


def rotated_logs(before):
    files = find_files(f"{DATA_DIR}/logs")
    return [item for item in files if ROTATED.fullmatch(item[0]) and item[2] < before]


def checked(command, **pipes):
    done = subprocess.run(["sudo", *PATIENCE, *command], stderr=subprocess.PIPE, check=False, **pipes)
    if done.returncode != 0:
        said = os.fsdecode(done.stderr).strip().splitlines()
        raise NotPacked(plain(said[0]) if said else f"{command[0]} ended with {done.returncode}")


def private(path, flags):
    return os.open(path, flags, 0o600)


def no_link(path, flags):
    return os.open(path, flags | os.O_NOFOLLOW)


def pack(command, partial, source, rights):
    """Args:
        command: writes the pack to its output.
        partial: the unfinished pack, which carries this name until it is whole.
        source: an open file, the input of the command.
        rights: user, group and mode of the pack.

    Raises:
        NotPacked: the command failed or the pack cannot be read back.
    """
    with contextlib.suppress(FileNotFoundError):
        os.unlink(partial)
    user, group, mode = rights
    with open(partial, "xb", opener=private) as out:
        checked(command, stdout=out, stdin=source)
        os.fchown(out.fileno(), user, group)
        os.fchmod(out.fileno(), mode)
        os.fsync(out.fileno())
    with open(partial, "rb") as whole:
        checked(["gzip", "-t"], stdin=whole)


@contextlib.contextmanager
def unfinished(partial):
    """Args:
        partial: the name of a pack until it is whole.

    Returns:
        A context in which that file may be written. It is gone at the end.
    """
    try:
        yield
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(partial)


@contextlib.contextmanager
def taken_away(path, info):
    """Args:
        path: a log.
        info: what is known of it.

    Returns:
        A context in which the log has another name. At its end the log is
        deleted, or after an error it is back in its place.
    """
    aside = f"{path}.packed"
    if os.path.lexists(aside):
        raise NotPacked(f"{os.path.basename(aside)} is in the way")
    os.rename(path, aside)
    try:
        if content(os.lstat(aside)) != content(info):
            raise Waits("changed while it was packed")
        yield
        os.unlink(aside)
    finally:
        if os.path.lexists(aside):
            put_back(aside, path)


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
    info = tree.stamps["."]
    if not stat.S_ISREG(info.st_mode) or abs(info.st_mtime - date) > 1:
        raise Waits("changed while it was listed")
    if in_use(tree):
        raise Waits("in use by a process")
    target = free_name(path, info.st_mtime)
    partial = f"{target}.partial"
    with unfinished(partial):
        with open(path, "rb", opener=no_link) as log:
            if content(os.fstat(log.fileno())) != content(info):
                raise Waits("changed while it was listed")
            pack(["gzip", "-c"], partial, log, (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)))
        os.utime(partial, ns=(info.st_atime_ns, info.st_mtime_ns), follow_symlinks=False)
        if in_use(tree):
            raise Waits("changed while it was packed")
        with taken_away(path, info):
            os.link(partial, target)


def open_archive():
    """Returns:
        The path of the folder for the archives. It is made when it is missing.
    """
    folder = f"{DATA_DIR}/archive"
    made = not os.path.lexists(folder)
    if made:
        os.mkdir(folder, 0o755)
    if not stat.S_ISDIR(os.lstat(folder).st_mode):
        raise NotPacked(f"{folder} is not a folder")
    handle = no_link(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        if made:
            os.fchown(handle, *ARCHIVE_OWNER)
    finally:
        os.close(handle)
    return folder


def export_sessions(old):
    """Args:
        old: path, size and date of the sessions to export.

    Returns:
        False when an archive of today is already there.
    """
    folder = open_archive()
    target = f"{folder}/sessions-{time.strftime('%Y%m%d', time.localtime())}.tar.gz"
    partial = f"{folder}/sessions.tar.gz.partial"
    if os.path.lexists(target):
        return False
    names = b"\0".join(os.fsencode(os.path.relpath(path, "/")) for path, _, _ in old)
    with open(os.memfd_create("names"), "w+b") as source, unfinished(partial):
        source.write(names)
        source.seek(0)
        pack(["tar", "-cz", "-C", "/", "--null", "-T", "-"], partial, source, (*ARCHIVE_OWNER, 0o644))
        os.link(partial, target)
    return True
