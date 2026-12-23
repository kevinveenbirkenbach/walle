import errno
import os
import re
import stat
from dataclasses import dataclass

PROC = "/proc"
GONE = (errno.ENOENT, errno.ESRCH, errno.EINVAL)
GIT_FOLDER_PARTS = {"HEAD", "refs", "packed-refs"}


class Halted(Exception):
    def __init__(self, why, removed):
        super().__init__(f"{'only partly deleted' if removed else 'not deleted'}: {why}")


@dataclass
class Tree:
    path: str
    stamps: dict

    @property
    def infos(self):
        return self.stamps.values()

    @property
    def size(self):
        return sum(info.st_size for info in self.infos if not stat.S_ISDIR(info.st_mode))

    @property
    def newest(self):
        return max(max(info.st_mtime, info.st_ctime) for info in self.infos)


def plain(name):
    """Args:
        name: a file name or a message that holds one.

    Returns:
        The same text on one line, with every sign spelled out that is not printable.
    """
    if name.isprintable():
        return name
    return "".join(char if char.isprintable() else ascii(char)[1:-1] for char in name)


def explain(error):
    if isinstance(error, OSError) and error.strerror:
        return plain(f"{error.strerror}: {error.filename}" if error.filename else error.strerror)
    return plain(str(error))


def below(path, folder):
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def stop(error):
    raise error


def walk(path):
    info = os.lstat(path)
    yield path, info
    if stat.S_ISDIR(info.st_mode):
        for root, dirs, files in os.walk(path, onerror=stop):
            for name in dirs + files:
                inner = os.path.join(root, name)
                yield inner, os.lstat(inner)


def look(path):
    return Tree(path, dict(walk(path)))


def content(info):
    return info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_size, info.st_mtime_ns


def unchanged(tree):
    seen = 0
    for path, info in walk(tree.path):
        known = tree.stamps.get(path)
        if known is None or (*content(known), known.st_ctime_ns) != (*content(info), info.st_ctime_ns):
            return False
        seen += 1
    return seen == len(tree.stamps)


def repositories(tree):
    """Args:
        tree: what `look` found.

    Returns:
        Every folder in it that git may use: working trees, bare clones and
        the kept data of submodules.
    """
    names = {}
    for path in tree.stamps:
        if path != tree.path:
            folder, name = os.path.split(path)
            names.setdefault(folder, set()).add(name)
    return [
        folder
        for folder, inside in names.items()
        if ".git" in inside
        or (os.path.basename(folder) != ".git" and "objects" in inside and inside & GIT_FOLDER_PARTS)
    ]


def remove(tree):
    """Args:
        tree: what `look` found, checked and unchanged.

    Raises:
        Halted: something in it changed or cannot be deleted; the rest stays.
    """
    removed = 0
    try:
        if not stat.S_ISDIR(tree.stamps[tree.path].st_mode):
            os.unlink(tree.path)
            return
        for root, dirs, files, folder in os.fwalk(tree.path, topdown=False, onerror=stop):
            for name in dirs + files:
                info = os.lstat(name, dir_fd=folder)
                if stat.S_ISDIR(info.st_mode):
                    os.rmdir(name, dir_fd=folder)
                    continue
                known = tree.stamps.get(os.path.join(root, name))
                if known is None or content(known) != content(info):
                    raise Halted(f"{plain(name)} changed meanwhile", removed)
                os.unlink(name, dir_fd=folder)
                removed += 1
        os.rmdir(tree.path)
    except OSError as error:
        raise Halted(explain(error), removed) from error


def target(link):
    try:
        name = os.readlink(link)
    except OSError as error:
        if error.errno in GONE:
            return None
        raise
    try:
        info = os.stat(link)
    except OSError:
        return name, None
    return name, (info.st_dev, info.st_ino)


def read_lines(path):
    try:
        with open(path, "rb") as table:
            return table.read().splitlines()
    except OSError as error:
        if error.errno in GONE:
            return []
        raise


def processes():
    return [name for name in os.listdir(PROC) if name.isdigit()]


def descriptors(pid):
    try:
        return os.listdir(f"{PROC}/{pid}/fd")
    except OSError as error:
        if error.errno in GONE:
            return []
        raise


def open_files():
    """Yields:
        Name and file number of everything the running processes have open,
        run or work in.
    """
    for pid in processes():
        links = ["cwd", "root", "exe", *(f"fd/{name}" for name in descriptors(pid))]
        yield from filter(None, (target(f"{PROC}/{pid}/{link}") for link in links))
        for line in read_lines(f"{PROC}/{pid}/maps"):
            fields = line.split(None, 5)
            if len(fields) == 6 and fields[5].startswith(b"/"):
                yield unescape(fields[5]), None


def in_use(tree):
    real = os.path.realpath(tree.path)
    numbers = {(info.st_dev, info.st_ino) for info in tree.infos}
    if os.path.exists(real):
        info = os.stat(real)
        numbers.add((info.st_dev, info.st_ino))
    return any(number in numbers or name.startswith(real) for name, number in open_files())


def unescape(name):
    return os.fsdecode(re.sub(rb"\\([0-7]{3})", lambda found: bytes([int(found[1], 8)]), name))


def mounts(pid):
    fields = [line.split(b" ") for line in read_lines(f"{PROC}/{pid}/mountinfo")]
    return [(row[2], unescape(row[3]), unescape(row[4])) for row in fields]


def mounted(path):
    """Args:
        path: an entry of the temp directory.

    Returns:
        How a mount touches it, or None: one lies in it, or a process sees it
        in another place, as a container does.
    """
    own = mounts("self")
    if any(below(point, path) for _, _, point in own):
        return "holds a mounted folder"
    device, root, point = max(reversed(own), key=lambda row: len(row[2]) if below(path, row[2]) else 0)
    inner = os.path.normpath(os.path.join(root, os.path.relpath(path, point)))
    tables = {tuple(mounts(pid)) for pid in ["self", *processes()]}
    if any(row[0] == device and below(row[1], inner) for table in tables for row in table):
        return "is mounted in another place"
    return None
