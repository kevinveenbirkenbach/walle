import contextlib
import io
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from homedisk import attached, home

BOX_ROOT = 1000000
IDENTITY = "3298b700-e11f-4e60-8c80-0de0feeae57b"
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


class HomeCase(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("MOUNT", "UNITS", "KEYS"):
            place = self.folder / name
            place.mkdir(mode=0o755)
            self.enterContext(unittest.mock.patch.object(home, name, place))
        self.enterContext(unittest.mock.patch.object(home, "MAPPER", self.folder / "mapper"))
        self.output = self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def plug(self, **fields):
        """
        Args:
            fields: what lsblk says about the disk.

        Returns:
            A disk of 3 MiB in a file; self.listed is what lsblk says about it
            from then on, self.number is the file with its number.
        """
        path = self.folder / "sda"
        path.write_bytes(bytes(3 * attached.EDGE))
        self.number = self.folder / "block" / "sda" / "diskseq"
        self.number.parent.mkdir(parents=True)
        self.number.write_text("7\n")
        disk = device("sda", path=str(path), size=3 * attached.EDGE, **fields)
        self.listed = {**disk}
        for name, stand_in in (
            ("BLOCK", self.folder / "block"),
            ("lsblk", lambda *_paths: [{**self.listed}]),
            ("run", unittest.mock.Mock()),
        ):
            self.enterContext(unittest.mock.patch.object(attached, name, stand_in))
        return disk

    def open_files(self):
        links = Path("/proc/self/fd").iterdir()
        return {os.readlink(link) for link in links if link.is_symlink()}

    def after(self, change, answer):
        """
        Args:
            change: function that runs while the owner types.
            answer: what the owner types.

        Returns:
            A stand-in for the function that asks.
        """

        def typed(_prompt):
            change()
            return answer

        return typed

    def swaps(self, disk):
        """
        Args:
            disk: what plug returned.

        Returns:
            Ways another disk can take its place, by their names.
        """

        def write(offset):
            with open(disk["path"], "r+b") as file:
                file.seek(offset)
                file.write(b"another")

        return {
            "its number": lambda: self.number.write_text("8\n"),
            "its label": lambda: self.listed.update(label="Photos"),
            "its UUID": lambda: self.listed.update(uuid="1234"),
            "its beginning": lambda: write(4096),
            "its end": lambda: write(3 * attached.EDGE - 512),
        }
