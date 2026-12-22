EMPTY = {
    "type": "disk",
    "size": 1000**4,
    "model": "Example",
    "serial": None,
    "fstype": None,
    "fsver": None,
    "label": None,
    "uuid": None,
    "mountpoints": [None],
    "maj:min": None,
}


def device(name, **fields):
    """
    Args:
        name: kernel name.
        fields: fields that differ from an empty disk.

    Returns:
        A device as attached.lsblk returns it.
    """
    return {**EMPTY, "name": name, "path": f"/dev/{name}", **fields}


def system_disk():
    root = device("root", type="crypt", fstype="ext4", mountpoints=["/"])
    part = device("vda2", type="part", fstype="crypto_LUKS", children=[root])
    return device("vda", serial="SYS", children=[part])
