from pathlib import Path

from health import smart
from host import RefusedError

CHIP = "ASM1352R"
BAYS = ("usbasm1352r,0", "usbasm1352r,1")
SEPARATE = "separate, every bay is a disk of its own"
JOINED = "joined to one big disk, so one broken disk loses everything"
MIRROR = "mirror, both bays hold the same data"
SINGLE = "one bay holds a disk, so nothing is joined"
UNKNOWN = "unknown, one disk is visible and the bays do not answer"


def text(path):
    return path.read_text(encoding="utf-8").strip() if path.is_file() else ""


def case_of(name, block=Path("/sys/block")):
    """
    Args:
        name: kernel name of a disk.
        block: folder with one entry per block device.

    Returns:
        The USB device folder and the name the case gives itself, or None when
        the disk sits in no case with this chip.
    """
    device = (block / name / "device").resolve()
    model = text(device / "model")
    for folder in device.parents:
        if (folder / "idVendor").is_file():
            title = model if CHIP in model else text(folder / "product")
            return (folder, title) if CHIP in title else None
    return None


def mode(shown, bays):
    """
    Args:
        shown: sizes in bytes of the disks the case shows.
        bays: sizes in bytes of the disks that answer from inside the case.

    Returns:
        One phrase: how the switch of the case combines its bays.
    """
    if len(shown) > 1:
        return SEPARATE
    if len(bays) == 1:
        return SINGLE
    if len(bays) == 2:
        return JOINED if shown[0] > max(bays) * 1.1 else MIRROR
    return UNKNOWN


def bay_sizes(path):
    """
    Args:
        path: the one disk a case shows.

    Returns:
        The size of every disk that answers from a bay.
    """
    sizes = []
    for bay in BAYS:
        try:
            answer = smart(path, "--device", bay)
        except RefusedError:
            return []
        if "user_capacity" in answer:
            sizes.append(answer["user_capacity"]["bytes"])
    return sizes


def report(disks):
    """
    Args:
        disks: disks of lsblk.

    Returns:
        One line per USB case with this chip.
    """
    cases = {}
    for disk in disks:
        case = case_of(disk["name"])
        if case:
            cases.setdefault(case, []).append(disk)
    lines = []
    for (_folder, title), members in cases.items():
        shown = [int(disk["size"]) for disk in members]
        bays = bay_sizes(members[0]["path"]) if len(members) == 1 else []
        lines.append(f"USB case {title}: {mode(shown, bays)}")
    return lines
