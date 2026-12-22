import json

from host import RefusedError, attempt

COUNTERS = {5: "replaced sectors", 197: "waiting sectors", 198: "unreadable sectors"}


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


def describe(answer):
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
        parts.append(f"{answer['power_on_time']['hours']} hours in use")
    for row in answer.get("ata_smart_attributes", {}).get("table", []):
        if row["id"] in COUNTERS:
            parts.append(f"{row['raw']['value']} {COUNTERS[row['id']]}")
    return ", ".join(parts)


def report(path):
    """
    Args:
        path: a disk.

    Returns:
        One phrase about its health, or why it is unknown.
    """
    try:
        return describe(smart(path))
    except RefusedError as error:
        return f"unknown, {error}; the package is smartmontools"
