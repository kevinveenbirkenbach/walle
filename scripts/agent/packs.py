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
ASIDE = ".packed"


class NotPacked(Exception):
    pass


class Waits(Exception):
    pass


@contextlib.contextmanager
def inside(folder):
    """Args:
        folder: a path in the data of Hermes.

    Returns:
        A context that works in this folder, whatever happens to its name.
        A link on the way to it is an error.
    """
    before = os.open(".", os.O_PATH | os.O_DIRECTORY)
    opened = [before, os.open(DATA_DIR, os.O_PATH | os.O_DIRECTORY)]
    try:
        for part in folder.split("/"):
            opened.append(os.open(part, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=opened[-1]))
        os.fchdir(opened[-1])
        yield
    finally:
        os.fchdir(before)
        for handle in opened:
            os.close(handle)


def as_owner(command):
    user, group = ARCHIVE_OWNER
    return ["setpriv", f"--reuid={user}", f"--regid={group}", "--clear-groups", *PATIENCE, *command]


def find_files(folder):
    """Args:
        folder: a folder in the data of Hermes.

    Returns:
        Path in the data, size and date of every file in the folder.

    Raises:
        NotPacked: the folder cannot be listed.
    """
    command = as_owner(["find", folder, "-ignore_readdir_race", "-type", "f", "-printf", "%s %T@ %p\\0"])
    done = subprocess.run(command, cwd=DATA_DIR, capture_output=True, check=False)
    if done.returncode != 0:
        raise NotPacked(f"cannot list {DATA_DIR}/{folder}")
    rows = [row.split(b" ", 2) for row in done.stdout.split(b"\0") if row]
    return sorted((os.fsdecode(path), int(size), float(date)) for size, date, path in rows)


def rotated_logs(files, before):
    return [item for item in files if ROTATED.fullmatch(item[0]) and item[2] < before]


def left_aside(files):
    """Args:
        files: what `find_files` found.

    Returns:
        The names of logs that a run had taken away when it was cut off.
    """
    logs = [path.removesuffix(ASIDE) for path, _, _ in files if path.endswith(ASIDE)]
    return sorted(log for log in logs if ROTATED.fullmatch(log))


def bring_back(path):
    """Args:
        path: a log that `left_aside` named. Another log that has this name
            by now is never replaced.
    """
    folder, name = os.path.split(path)
    aside = f"{name}{ASIDE}"
    with inside(folder):
        if os.path.lexists(name) and os.path.samestat(os.lstat(name), os.lstat(aside)):
            os.unlink(aside)
        else:
            put_back(aside, name)


def checked(command, **pipes):
    done = subprocess.run(as_owner(command), stderr=subprocess.PIPE, check=False, **pipes)
    if done.returncode != 0:
        said = os.fsdecode(done.stderr).strip().splitlines()
        raise NotPacked(plain(said[0]) if said else f"{command[0]} ended with {done.returncode}")


def private(path, flags):
    return os.open(path, flags, 0o600)


def no_link(path, flags):
    return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK)


def pack(command, folder, partial, source, rights):
    """Args:
        command: writes the pack to its output.
        folder: where the command works.
        partial: the unfinished pack, which carries this name until it is whole.
        source: an open file, the input of the command.
        rights: user, group and mode of the pack.

    Returns:
        What the system says about the whole pack.

    Raises:
        NotPacked: the command failed or the pack cannot be read back.
    """
    with contextlib.suppress(FileNotFoundError):
        os.unlink(partial)
    user, group, mode = rights
    with open(partial, "x+b", opener=private) as out:
        checked(command, cwd=folder, stdout=out, stdin=source)
        os.fchown(out.fileno(), user, group)
        os.fchmod(out.fileno(), mode)
        os.fsync(out.fileno())
        os.lseek(out.fileno(), 0, os.SEEK_SET)
        checked(["gzip", "-t"], stdin=out)
        return os.fstat(out.fileno())


def give_name(partial, whole, target):
    """Args:
        partial: the name of a pack until now.
        whole: what `pack` said about it.
        target: the name it gets. What has it by now is never replaced.

    Raises:
        NotPacked: something else lies under the first name by now.
    """
    os.link(partial, target, follow_symlinks=False)
    if not os.path.samestat(os.lstat(target), whole):
        os.unlink(target)
        raise NotPacked(f"{partial} was replaced meanwhile")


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
    aside = f"{path}{ASIDE}"
    if os.path.lexists(aside):
        raise NotPacked(f"{aside} is in the way")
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
        path: a rotated log, as `find_files` names it.
        date: when it was changed last, as the listing said.

    Raises:
        Waits: a process still works with it, so it stays for now.
        NotPacked: packing failed, the log stays as it is.
    """
    folder, name = os.path.split(path)
    with inside(folder):
        pack_here(name, date)


def pack_here(path, date):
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
            whole = pack(["gzip", "-c"], ".", partial, log, (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)))
        os.utime(partial, ns=(info.st_atime_ns, info.st_mtime_ns), follow_symlinks=False)
        if in_use(tree):
            raise Waits("changed while it was packed")
        with taken_away(path, info):
            give_name(partial, whole, target)


def make_archive():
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


def export_sessions(old):
    """Args:
        old: path, size and date of the sessions to export.

    Returns:
        False when an archive of today is already there.
    """
    make_archive()
    target = f"sessions-{time.strftime('%Y%m%d', time.localtime())}.tar.gz"
    partial = "sessions.tar.gz.partial"
    names = b"\0".join(os.fsencode(path) for path, _, _ in old)
    with inside("archive"):
        if os.path.lexists(target):
            return False
        with open(os.memfd_create("names"), "w+b") as source, unfinished(partial):
            source.write(names)
            source.seek(0)
            whole = pack(["tar", "-cz", "--null", "-T", "-"], DATA_DIR, partial, source, (*ARCHIVE_OWNER, 0o644))
            give_name(partial, whole, target)
    return True
