from pathlib import Path

from health import describe, smart
from host import RefusedError, human, printable

CHIP = "ASM1352R"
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


def answers(path):
    """
    Args:
        path: a disk the case shows.

    Returns:
        What smartctl says about the disk in each bay that answers.
    """
    found = {}
    for bay in (0, 1):
        try:
            answer = smart(path, "--device", f"usbasm1352r,{bay}")
        except RefusedError:
            return {}
        if "user_capacity" in answer:
            found[bay] = answer
    return found


def describe_bay(bay, answer):
    """
    Args:
        bay: number of the bay.
        answer: what smartctl says about the disk in it.

    Returns:
        One line about the disk as it calls itself, not as the case shows it.
    """
    size = human(answer["user_capacity"]["bytes"])
    model = printable(answer.get("model_name", "unknown model"))
    serial = printable(answer.get("serial_number", "none"))
    about = f"{size}, {model}, own serial {serial}"
    return f"  bay {bay}: {about}, health: {describe(answer)}"


def report(disks):
    """
    Args:
        disks: disks of lsblk.

    Returns:
        One line per USB case with this chip, and one per bay that answers.
    """
    cases = {}
    for disk in disks:
        case = case_of(disk["name"])
        if case:
            cases.setdefault(case, []).append(disk)
    lines = []
    for (_folder, title), members in cases.items():
        shown = [int(disk["size"]) for disk in members]
        bays = answers(members[0]["path"])
        sizes = [answer["user_capacity"]["bytes"] for answer in bays.values()]
        lines.append(f"USB case {printable(title)}: {mode(shown, sizes)}")
        lines += [describe_bay(bay, answer) for bay, answer in bays.items()]
    return lines
