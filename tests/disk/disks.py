import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "scripts" / "pi" / "disk"
sys.path.insert(0, str(TOOL))

EMPTY = {
    "size": 1000**4,
    "model": "Example",
    "serial": None,
    "fstype": None,
    "fsver": None,
    "label": None,
    "uuid": None,
    "mountpoints": [None],
}


def device(name, kind="disk", **fields):
    """
    Args:
        name: kernel name.
        kind: type lsblk reports.
        fields: fields that differ from an empty disk.

    Returns:
        A device as attached.lsblk returns it.
    """
    return {**EMPTY, "name": name, "path": f"/dev/{name}", "type": kind, **fields}


def system_disk():
    root = device("root", "crypt", fstype="ext4", mountpoints=["/"])
    part = device("vda2", "part", fstype="crypto_LUKS", children=[root])
    return device("vda", serial="SYS", children=[part])
