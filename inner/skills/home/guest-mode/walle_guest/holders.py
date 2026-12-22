import fnmatch
import glob
import os
import stat
from dataclasses import dataclass

DELETED = " (deleted)"
MAP_FIELDS = 6


@dataclass(frozen=True, order=True)
class Holder:
    pid: int
    name: str
    device: str

    def __str__(self):
        return f"{self.name} (process {self.pid}) holds {self.device}"


def nodes(patterns):
    found = {}
    for path in sorted(path for pattern in patterns for path in glob.glob(pattern)):
        info = os.stat(path)
        if stat.S_ISCHR(info.st_mode):
            found[info.st_rdev] = path
    return found


def matches(path, patterns):
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def opened(process, patterns, known):
    for handle in (process / "fd").iterdir():
        try:
            path = os.readlink(handle).removesuffix(DELETED)
            info = os.stat(handle)
        except (FileNotFoundError, ProcessLookupError):
            continue
        if matches(path, patterns):
            yield path
        elif stat.S_ISCHR(info.st_mode) and info.st_rdev in known:
            # A container may see the same device under another name.
            yield known[info.st_rdev]


def mapped(process, patterns):
    # A camera keeps filming into mapped memory after its file is closed.
    for line in (process / "maps").read_text(encoding="utf-8", errors="replace").splitlines():
        fields = line.split(maxsplit=MAP_FIELDS - 1)
        if len(fields) == MAP_FIELDS and matches(path := fields[-1].removesuffix(DELETED), patterns):
            yield path


def scan(patterns, proc):
    """
    Args:
        patterns: device files, as patterns.
        proc: folder of the kernel with one folder per process.

    Returns:
        The Holders, and the number of processes that could not be looked into.
    """
    known = nodes(patterns)
    found, hidden = set(), 0
    for process in proc.iterdir():
        if not process.name.isdigit():
            continue
        try:
            name = (process / "comm").read_text(encoding="utf-8", errors="replace").strip()
            devices = {*opened(process, patterns, known), *mapped(process, patterns)}
        except PermissionError:
            hidden += 1
            continue
        except (FileNotFoundError, ProcessLookupError):
            continue
        found |= {Holder(int(process.name), name, device) for device in devices}
    return sorted(found), hidden
