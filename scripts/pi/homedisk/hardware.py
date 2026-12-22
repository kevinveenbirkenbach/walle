import json
from pathlib import Path

from .host import RefusedError, attempt, human, told

COUNTERS = {5: "replaced sectors", 197: "waiting sectors", 198: "unreadable sectors"}
BLOCK = Path("/sys/block")
CHIP = "ASM1352R"
SEPARATE = "separate, every bay is a disk of its own"
JOINED = "joined to one big disk, so one broken disk loses everything"
MIRROR = "mirror, both bays hold the same data"
SINGLE = "only one bay answers: it holds the only disk, or half of a mirror"
UNKNOWN = "unknown, one disk is visible and the bays do not answer"


def smart(path, *options):
    """
    Args:
        path: a disk.
        options: further smartctl arguments, e.g. the bay of a USB case.

    Returns:
        The answer of smartctl as a mapping.
    """
    command = ["smartctl", "--json", "--info", "--health", "--attributes"]
    return json.loads(attempt([*command, *options, path]).stdout)


def verdict(answer):
    """
    Args:
        answer: the mapping smart returned.

    Returns:
        One phrase: the disk's own verdict, its age and its broken sectors.
    """
    if "smart_status" not in answer:
        return "unknown, the disk answers no health question"
    parts = ["good" if answer["smart_status"]["passed"] else "FAILING, copy it now"]
    if "power_on_time" in answer:
        parts.append(f"{answer['power_on_time']['hours']} h in use")
    for row in answer.get("ata_smart_attributes", {}).get("table", []):
        if row["id"] in COUNTERS:
            parts.append(f"{row['raw']['value']} {COUNTERS[row['id']]}")
    return ", ".join(parts)


def health_of(path):
    """
    Args:
        path: a disk.

    Returns:
        One phrase about its health, or why it is unknown.
    """
    try:
        return verdict(smart(path))
    except RefusedError as error:
        return f"unknown, {error}; the package is smartmontools"


def text(path):
    return path.read_text(encoding="utf-8").strip() if path.is_file() else ""


def case_of(name, block):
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
    if bays and shown[0] > min(bays) * 1.1:
        return JOINED
    return (UNKNOWN, SINGLE, MIRROR)[len(bays)]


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
    model = told(answer.get("model_name"), "unknown model")
    serial = told(answer.get("serial_number"), "none")
    about = f"{size}, {model}, own serial {serial}"
    return f"  bay {bay}: {about}, health: {verdict(answer)}"


def cases_of(disks):
    """
    Args:
        disks: disks of lsblk.

    Returns:
        One line per USB case with this chip, and one per bay that answers.
    """
    cases = {}
    for disk in disks:
        case = case_of(disk["name"], BLOCK)
        if case:
            cases.setdefault(case, []).append(disk)
    lines = []
    for (_folder, title), members in cases.items():
        shown = [int(disk["size"]) for disk in members]
        bays = answers(members[0]["path"])
        sizes = [answer["user_capacity"]["bytes"] for answer in bays.values()]
        lines.append(f"USB case {told(title, CHIP)}: {mode(shown, sizes)}")
        lines += [describe_bay(bay, answer) for bay, answer in bays.items()]
    return lines
