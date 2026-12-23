import errno
import glob
import os
import re
import stat
import tempfile
from dataclasses import dataclass, replace

PROC = "/proc"
LOOPS = "/sys/block/loop*/loop/backing_file"
GONE = (errno.ENOENT, errno.ESRCH, errno.EINVAL)
FULL = (errno.ENOSPC, errno.EDQUOT)
SHELF = ".walle-cleanup-"
PATIENCE = ("timeout", "-k", "10", "7200")
WORDS = (rb"[\0=:,]", rb"[\0=:,;'\"()<>|&\s]")


class Kept(Exception):
    pass


class Halted(Exception):
    def __init__(self, why, removed):
        super().__init__(f"{'only partly deleted' if removed else 'not deleted'}: {why}")


@dataclass
class Tree:
    path: str
    real: str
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
    yield ".", info
    if stat.S_ISDIR(info.st_mode):
        for root, dirs, files in os.walk(path, onerror=stop):
            for name in dirs + files:
                inner = os.path.join(root, name)
                yield inner.removeprefix(f"{path}/"), os.lstat(inner)


def glance(path):
    return Tree(path, os.path.realpath(path), {".": os.lstat(path)})


def look(path):
    return Tree(path, os.path.realpath(path), dict(walk(path)))


def content(info):
    return info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_size, info.st_mtime_ns


def unchanged(tree):
    """Args:
        tree: what `look` found, moved since then.

    Returns:
        Whether it is still the same. The move itself is the only change that
        does not count.
    """
    seen = 0
    for name, info in walk(tree.path):
        known = tree.stamps.get(name)
        if known is None or content(known) != content(info):
            return False
        if name != "." and known.st_ctime_ns != info.st_ctime_ns:
            return False
        seen += 1
    return seen == len(tree.stamps)


def put_back(hidden, place):
    """Args:
        hidden: where an entry lies.
        place: where it belongs. What lies there by now is never replaced.
    """
    if not stat.S_ISDIR(os.lstat(hidden).st_mode):
        try:
            os.link(hidden, place, follow_symlinks=False)
            os.unlink(hidden)
            return
        except OSError as error:
            if error.errno not in FULL:
                raise
    if os.path.lexists(place):
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), place)
    os.rename(hidden, place)


def delete(tree):
    """Args:
        tree: what `look` found and nobody needs.

    Raises:
        Halted: something in it changed or cannot be deleted; the rest stays.
    """
    removed = 0
    try:
        if not stat.S_ISDIR(tree.stamps["."].st_mode):
            if content(os.lstat(tree.path)) != content(tree.stamps["."]):
                raise Halted("it changed meanwhile", removed)
            os.unlink(tree.path)
            return
        for root, dirs, files, folder in os.fwalk(tree.path, topdown=False, onerror=stop):
            for name in dirs + files:
                info = os.lstat(name, dir_fd=folder)
                if stat.S_ISDIR(info.st_mode):
                    os.rmdir(name, dir_fd=folder)
                    continue
                known = tree.stamps.get(os.path.join(root, name).removeprefix(f"{tree.path}/"))
                if known is None or content(known) != content(info):
                    raise Halted(f"{plain(name)} changed meanwhile", removed)
                os.unlink(name, dir_fd=folder)
                removed += 1
        os.rmdir(tree.path)
    except OSError as error:
        raise Halted(explain(error), removed) from error


def delete_unless(needed, tree):
    reason = needed(tree)
    if reason:
        raise Kept(reason)
    delete(tree)


def remove(tree, needed):
    """Args:
        tree: what `look` found.
        needed: tells why a tree has to stay, or None.

    Raises:
        Kept: it has to stay and is back in its place.
        Halted: something in it cannot be deleted. The rest is back in its place.
    """
    try:
        shelf = tempfile.mkdtemp(prefix=SHELF, dir=os.path.dirname(tree.path))
    except OSError as error:
        if error.errno not in FULL:
            raise
        delete_unless(needed, tree)
        return
    hidden = replace(tree, path=os.path.join(shelf, os.path.basename(tree.path)))
    try:
        os.rename(tree.path, hidden.path)
        delete_unless(needed, hidden)
    except FileNotFoundError as error:
        raise Kept("vanished before it was deleted") from error
    finally:
        if os.path.lexists(hidden.path):
            put_back(hidden.path, tree.path)
        os.rmdir(shelf)


def shelves(root):
    """Args:
        root: the temp directory.

    Returns:
        The folders of runs that were cut off while they had an entry there.
    """
    found = [item.path for item in os.scandir(root) if item.name.startswith(SHELF)]
    return [shelf for shelf in found if os.lstat(shelf).st_uid == os.geteuid()]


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


def read(path):
    try:
        with open(path, "rb") as file:
            return file.read()
    except OSError as error:
        if error.errno in GONE:
            return b""
        raise


def processes():
    return [name for name in os.listdir(PROC) if name.isdigit()]


def awake(place):
    row = read(f"{PROC}/{place}/stat")
    return bool(row) and row.rpartition(b")")[2].split()[0] not in (b"Z", b"X")


def living():
    """Returns:
        Where to look below the folder of the processes: every process, and
        in the place of one that has ended the threads that still go on.
    """
    for pid in processes():
        if awake(pid):
            yield pid
            continue
        yield from filter(awake, [f"{pid}/task/{thread}" for thread in listed(pid, "task")])


def listed(place, folder):
    try:
        return os.listdir(f"{PROC}/{place}/{folder}")
    except OSError as error:
        if error.errno in GONE or not awake(place):
            return []
        raise


def open_files(place):
    """Args:
        place: a process, as `living` names it.

    Returns:
        One by one the name and file number of everything it has open, runs
        or works in.
    """
    links = ["cwd", "root", "exe", *(f"fd/{name}" for name in listed(place, "fd"))]
    links += [f"task/{thread}/cwd" for thread in listed(place, "task")]
    yield from filter(None, (target(f"{PROC}/{place}/{link}") for link in links))
    for line in read(f"{PROC}/{place}/maps").splitlines():
        fields = line.split(None, 5)
        if len(fields) == 6 and fields[5].startswith(b"/"):
            major, minor = (int(part, 16) for part in fields[3].split(b":"))
            yield unescape(fields[5]), (os.makedev(major, minor), int(fields[4]))


def words(text):
    return {word for signs in WORDS for word in re.split(signs, text) if word}


def settings(place):
    """Args:
        place: a process, as `living` names it.

    Returns:
        The settings it was started with. The folder it worked in before
        does not count.
    """
    rows = read(f"{PROC}/{place}/environ").split(b"\0")
    return b"\0".join(row for row in rows if not row.startswith((b"PWD=", b"OLDPWD=")))


def named_files(typed, given, place):
    """Args:
        typed: the command line of a process.
        given: its settings.
        place: the process, as `living` names it.

    Returns:
        Every file they may mean. In the settings only a whole path counts.
    """
    folder = target(f"{PROC}/{place}/cwd")
    if folder is None:
        return set()
    paths = {word for word in words(given) if word.startswith(b"/")}
    return {os.path.join(folder[0], os.fsdecode(word)) for word in words(typed) | paths}


def loop_files():
    return [os.fsdecode(read(path).removesuffix(b"\n")) for path in glob.glob(LOOPS)]


def in_use(tree):
    numbers = {(info.st_dev, info.st_ino) for info in tree.infos}
    if os.path.exists(tree.real):
        info = os.stat(tree.real)
        numbers.add((info.st_dev, info.st_ino))
    names = set(loop_files())
    called = b"|".join({re.escape(os.fsencode(name)) for name in (tree.path, tree.real)})
    inside = re.compile(b"(" + called + rb")(?![\w.-])")
    for place in living():
        if any(number in numbers or name.startswith(tree.real) for name, number in open_files(place)):
            return True
        typed, given = read(f"{PROC}/{place}/cmdline"), settings(place)
        said = typed + b"\0" + given
        if inside.search(said) or inside.search(said.replace(b"\\", b"")):
            return True
        names |= named_files(typed, given, place)
    return any(below(os.path.normpath(name), tree.real) or below(os.path.realpath(name), tree.real) for name in names)


def unescape(name):
    return os.fsdecode(re.sub(rb"\\([0-7]{3})", lambda found: bytes([int(found[1], 8)]), name))
