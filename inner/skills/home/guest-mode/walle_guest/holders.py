import contextlib
import fnmatch
import glob
import os
import stat
from dataclasses import dataclass
from itertools import chain

DELETED = " (deleted)"
MAP_FIELDS = 6


@dataclass(frozen=True, order=True)
class Holder:
    pid: int
    name: str
    device: str
    writes: bool = False

    def __str__(self):
        return f"{self.name} (process {self.pid}) {'still writes into' if self.writes else 'holds'} {self.device}"


def nodes(patterns):
    found = {}
    for path in sorted(path for pattern in patterns for path in glob.glob(pattern)):
        info = os.stat(path)
        if stat.S_ISCHR(info.st_mode):
            found[info.st_rdev] = path
    return found


def matches(path, patterns):
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def per_thread(process, read):
    """
    Args:
        process: folder of a process.
        read: takes the folder of one thread and returns what it shows.

    Returns:
        An iterator with one result per thread that is still there.
    """
    # Exception: a thread keeps its open files when the first thread of its process is gone, and only its own folder shows them.
    for thread in (process / "task").iterdir():
        with contextlib.suppress(FileNotFoundError, ProcessLookupError):
            yield read(thread)


def opened(process, patterns, known):
    for handle in chain.from_iterable(per_thread(process, lambda thread: list((thread / "fd").iterdir()))):
        try:
            path = os.readlink(handle).removesuffix(DELETED)
            info = os.stat(handle)
        except (FileNotFoundError, ProcessLookupError):
            continue
        if matches(path, patterns):
            yield path
        elif stat.S_ISCHR(info.st_mode) and info.st_rdev in known:
            # Exception: a container may see the same device under another name.
            yield known[info.st_rdev]


def mapping(process):
    texts = per_thread(process, lambda thread: (thread / "maps").read_text(encoding="utf-8", errors="replace"))
    return next(filter(None, texts), "").splitlines()


def mapped(process, patterns):
    # Exception: a camera keeps filming into mapped memory after its file is closed.
    for line in mapping(process):
        fields = line.split(maxsplit=MAP_FIELDS - 1)
        if len(fields) == MAP_FIELDS and matches(path := fields[-1].removesuffix(DELETED), patterns):
            yield path


def writable(handle):
    """
    Args:
        handle: path of an open file, in the fd folder of a thread.

    Returns:
        True when the process may write through it.
    """
    text = (handle.parent.with_name("fdinfo") / handle.name).read_text(encoding="utf-8")
    flags = next(line.split()[1] for line in text.splitlines() if line.startswith("flags:"))
    return int(flags, 8) & os.O_ACCMODE != os.O_RDONLY


def writing(process, memories):
    """
    Args:
        process: folder of a process.
        memories: (device, number) of a memory file to its path.

    Returns:
        An iterator with the memory files the process opened for writing; the rights of a file only count while it is opened.
    """
    for handle in chain.from_iterable(per_thread(process, lambda thread: list((thread / "fd").iterdir()))):
        with contextlib.suppress(FileNotFoundError, ProcessLookupError):
            info = os.stat(handle)
            if (path := memories.get((info.st_dev, info.st_ino))) and writable(handle):
                yield path
    names = {(number, os.path.basename(path)): path for (_device, number), path in memories.items()}
    for line in mapping(process):
        fields = line.split(maxsplit=MAP_FIELDS - 1)
        if len(fields) == MAP_FIELDS and "w" in fields[1] and fields[1].endswith("s"):
            # Exception: some file systems show another device number here, so the number of the file and its name have to do.
            key = (int(fields[4]), os.path.basename(fields[5].removesuffix(DELETED)))
            if key in names:
                yield names[key]


def scan(patterns, proc, memories):
    """
    Args:
        patterns: device files, as patterns.
        proc: folder of the kernel with one folder per process.
        memories: (device, number) of a memory file to its path.

    Returns:
        The Holders of a device or of a memory file open for writing, and the number of processes that could not be looked into.
    """
    known = nodes(patterns)
    found, hidden = set(), 0
    for process in proc.iterdir():
        if not process.name.isdigit():
            continue
        try:
            name = (process / "comm").read_text(encoding="utf-8", errors="replace").strip()
            devices = {*opened(process, patterns, known), *mapped(process, patterns)}
            files = set(writing(process, memories)) if memories else set()
        except PermissionError:
            hidden += 1
            continue
        except (FileNotFoundError, ProcessLookupError):
            continue
        found |= {Holder(int(process.name), name, device) for device in devices}
        found |= {Holder(int(process.name), name, file, writes=True) for file in files}
    return sorted(found), hidden
