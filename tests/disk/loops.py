import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import attached
from host import run

READY = (
    os.geteuid() == 0
    and Path("/dev/mapper/control").exists()
    and shutil.which("cryptsetup") is not None
)
SECRET = b"only-for-this-test"
FAST = ["--pbkdf", "pbkdf2", "--pbkdf-force-iterations", "1000", "--key-file", "-"]
FOLDER = "Old holidays"
FILE = "private-name.txt"


def digest(image):
    os.sync()
    return hashlib.sha256(image.read_bytes()).hexdigest()


@contextmanager
def mount(path, *options):
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run(["mount", *options, path, folder], check=True)
        try:
            yield Path(folder)
        finally:
            subprocess.run(["umount", folder], check=True)


@contextmanager
def unlocked(path):
    run(["cryptsetup", "open", "--key-file", "-", path, "homedisk-test-fill"], SECRET)
    try:
        yield "/dev/mapper/homedisk-test-fill"
    finally:
        run(["udevadm", "settle"])
        run(["cryptsetup", "close", "homedisk-test-fill"])


@unittest.skipUnless(READY, "needs root and the device mapper")
class LoopCase(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.serials = {}
        real = attached.lsblk

        def lsblk(*paths):
            found = real(*paths)
            if paths:
                return found
            return [
                {**node, "type": "disk", "serial": self.serials[node["path"]]}
                for node in found
                if node["path"] in self.serials
            ]

        self.enterContext(mock.patch.object(attached, "lsblk", lsblk))
        self.enterContext(
            mock.patch.object(attached, "is_physical", lambda _name: True)
        )

    def image(self, name, megabytes):
        path = self.folder / name
        path.touch()
        os.truncate(path, megabytes * 1024**2)
        return path

    def attach(self, image, serial):
        command = ["losetup", "--find", "--show", "--partscan", str(image)]
        path = run(command).strip()
        self.addCleanup(run, ["losetup", "--detach", path])
        self.serials[path] = serial
        return path

    def fill(self, device, extra=()):
        """
        Args:
            device: where an ext4 is made.
            extra: function that gets the mounted folder, or nothing.
        """
        run(["mkfs.ext4", "-q", device])
        with mount(device) as folder:
            (folder / FOLDER).mkdir()
            (folder / FOLDER / FILE).write_bytes(b"x" * 100000)
            for change in extra:
                change(folder)

    def left_open(self, serial):
        """
        Args:
            serial: serial the disk reports.

        Returns:
            Image and loop device of an encrypted ext4 that was pulled while
            it was mounted, so changes wait in its journal.
        """
        whole, pulled = self.image("whole", 64), self.folder / "pulled"
        path = self.attach(whole, "FILLING")
        run(["cryptsetup", "luksFormat", "--batch-mode", *FAST, path], SECRET)
        with unlocked(path) as device:
            run(["mkfs.ext4", "-q", device])
            with mount(device) as folder:
                (folder / FOLDER).mkdir()
                (folder / FOLDER / FILE).write_bytes(b"x" * 100000)
                os.sync()
                shutil.copyfile(whole, pulled)
        del self.serials[path]
        return pulled, self.attach(pulled, serial)
