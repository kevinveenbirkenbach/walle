import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock
from contextlib import contextmanager
from pathlib import Path

from homedisk import attached
from homedisk.host import run

NEEDED = ("cryptsetup", "losetup", "udevadm", "mkfs.xfs", "mkfs.btrfs")
READY = (
    os.geteuid() == 0
    and "device-mapper" in Path("/proc/misc").read_text(encoding="utf-8")
    and all(map(shutil.which, NEEDED))
)
SECRET = b"only-for-this-test"
FAST = ["--pbkdf", "pbkdf2", "--pbkdf-force-iterations", "1000", "--key-file", "-"]
SIZES = {"ext4": 64, "xfs": 340, "btrfs": 160}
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
    name = f"homedisk-test-{Path(path).name}"
    run(["cryptsetup", "open", "--key-file", "-", path, name], SECRET)
    try:
        yield f"/dev/mapper/{name}"
    finally:
        run(["udevadm", "settle"])
        run(["cryptsetup", "close", name])


@unittest.skipUnless(READY, f"needs root, the device mapper and {NEEDED}")
class LoopCase(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.serials = {}
        real = attached.lsblk

        def lsblk(*paths):
            found = real(*paths)
            ours = [
                {**node, "type": "disk", "serial": self.serials[node["path"]]}
                for node in found
                if node["path"] in self.serials
            ]
            return found if paths and not ours else ours

        self.enterContext(unittest.mock.patch.object(attached, "lsblk", lsblk))
        self.enterContext(
            unittest.mock.patch.object(attached, "is_physical", lambda _name: True)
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

    def mirror(self, *serials):
        """
        Args:
            serials: what the two disks report.

        Returns:
            Images of two encrypted disks that hold one btrfs mirror.
        """
        images = [self.image(serial, SIZES["btrfs"]) for serial in serials]
        paths = [self.attach(image, image.name) for image in images]
        for path in paths:
            run(["cryptsetup", "luksFormat", "--batch-mode", *FAST, path], SECRET)
        with unlocked(paths[0]) as left, unlocked(paths[1]) as right:
            run(["mkfs.btrfs", "-q", "-d", "raid1", "-m", "raid1", left, right])
            with mount(left) as folder:
                (folder / FOLDER).mkdir()
        return images

    def left_open(self, serial, kind):
        """
        Args:
            serial: serial the disk reports.
            kind: file system inside the encryption.

        Returns:
            Image and loop device of an encrypted disk that was pulled while
            it was mounted, so changes wait in its journal.
        """
        whole, pulled = self.image("whole", SIZES[kind]), self.folder / "pulled"
        path = self.attach(whole, "FILLING")
        run(["cryptsetup", "luksFormat", "--batch-mode", *FAST, path], SECRET)
        with unlocked(path) as device:
            run([f"mkfs.{kind}", "-q", device])
            with mount(device) as folder:
                (folder / FOLDER).mkdir()
                (folder / FOLDER / FILE).write_bytes(b"x" * 100000)
                run(["fsfreeze", "--freeze", str(folder)])
                run(["fsfreeze", "--unfreeze", str(folder)])
                with open(folder / "newest.txt", "wb") as file:
                    file.write(b"only in the journal")
                    file.flush()
                    os.fsync(file.fileno())
                os.sync() if kind == "ext4" else run(["blockdev", "--flushbufs", path])
                shutil.copyfile(whole, pulled)
        del self.serials[path]
        return pulled, self.attach(pulled, serial)
