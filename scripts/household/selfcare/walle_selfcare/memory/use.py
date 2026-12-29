import re
from typing import NamedTuple

from walle_selfcare.memory import table

GROUPS = "sys/fs/cgroup"
PAYLOAD = "lxc.payload."
HOMES = re.compile(r"home-([a-z][a-z0-9-]*)_\1")
SLICES = ("walle.slice", "system.slice", "system.slice/*.slice")
CACHE = ("active_file", "inactive_file")
MIB = 1 << 20


class Box(NamedTuple):
    folder: str
    instance: str
    project: str


class Use(NamedTuple):
    row: table.Row
    takes: list
    limits: list


def boxes(place):
    """Args:
        place: holds root, instance and project of this Pi.

    Returns:
        The boxes that run now, by their name in the table.
    """
    own, found = f"{place.project}_{place.instance}", {}
    if place.project == "default":
        own = place.instance
    names = [p.name.removeprefix(PAYLOAD) for p in (place.root / GROUPS).glob(f"{PAYLOAD}*")]
    for name in sorted(names):
        home = HOMES.fullmatch(name)
        folder = f"{GROUPS}/{PAYLOAD}{name}"
        if name == own:
            found[table.WALLE] = Box(folder, place.instance, place.project)
        elif home:
            found[table.HOME] = Box(folder, home[1], f"home-{home[1]}")
        elif name == f"{table.SECOND}_{table.SECOND}":
            found[table.SECOND] = Box(folder, table.SECOND, table.SECOND)
    return found


def base(root, running, row):
    """Args:
        root: / on the Pi, a folder with stand-in files in a test.
        running: what boxes returned.
        row: a line of the table.

    Returns:
        The top group of the place this program runs in, or None while its box does not run.
    """
    box = row.program if row.kind == table.BOX else None
    if row.place in table.INSIDE:
        box = table.INSIDE[row.place]
    if box is None:
        return root / GROUPS
    return root / running[box].folder if box in running else None


def folders(root, running, row):
    """Args:
        root: / on the Pi, a folder with stand-in files in a test.
        running: what boxes returned.
        row: a line of the table.

    Returns:
        The groups of the kernel this program runs in now; none while it does not run.
    """
    top = base(root, running, row)
    if top is None:
        return []
    if row.kind == table.BOX:
        return [top]
    if row.kind == table.GROUP:
        return [path for path in [top / row.program] if path.is_dir()]
    name = f"{row.program}*.service" if row.program[-1] in "@-" else f"{row.program}.service"
    return sorted(path for part in SLICES for path in top.glob(f"{part}/{name}"))


def counters(path):
    """Args:
        path: file of the kernel with one name and one number per line.

    Returns:
        The numbers by name.
    """
    lines = path.read_text(encoding="ascii").splitlines()
    return {name: int(number) for name, number in (line.split() for line in lines)}


def taken(folder):
    """Args:
        folder: group of the kernel.

    Returns:
        Bytes that cannot be given back at once. Copies of files are left out, because the kernel
        drops them as soon as somebody needs the room.
    """
    cache = counters(folder / "memory.stat")
    now = int((folder / "memory.current").read_text(encoding="ascii"))
    return max(0, now - sum(cache[name] for name in CACHE))


def allowed(folder):
    """Args:
        folder: group of the kernel.

    Returns:
        MiB it may take, read from the kernel that runs, or None when there is no limit.
    """
    text = (folder / "memory.max").read_text(encoding="ascii").strip()
    return None if text == "max" else int(text) // MIB


def look(place):
    """Args:
        place: holds root, instance and project of this Pi.

    Returns:
        What every program takes and may take that runs now, one number for each of its units. One
        that ends while he looks is left out.
    """
    running, seen = boxes(place), []
    for row in table.rows():
        try:
            groups = folders(place.root, running, row)
            if groups:
                takes = [taken(folder) // MIB for folder in groups]
                seen.append(Use(row, takes, [allowed(folder) for folder in groups]))
        except OSError:
            continue
    return seen


def total(root):
    """Args:
        root: / or a folder with stand-in files.

    Returns:
        MiB of memory the Pi really has.
    """
    lines = (root / "proc/meminfo").read_text(encoding="ascii").splitlines()
    sizes = [line.split()[1] for line in lines if line.startswith("MemTotal:")]
    return int(sizes[0]) // 1024
