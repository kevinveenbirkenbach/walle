import os
import re
import subprocess
from pathlib import Path
from unittest.mock import patch

from .. import PROGRAM
from .._rig import Rig, toml
from . import _rights as rights

HERE = Path(__file__).resolve().parent
ADMIN = (
    *("cp", "dbclient", "getent", "id", "install", "journalctl", "lsinitramfs"),
    *("mv", "runuser", "ssh-keygen", "sshd", "systemctl", "update-initramfs"),
    "useradd",
)
FOLDERS = (
    *("admin", "accounts", "active", "enabled"),
    *("etc/systemd/system", "usr/local/lib", "var/lib"),
)
OLD = "the old one\n"
LEFT = (".next", ".old", ".new")
SYSTEM = re.compile(r"(?<![\w.$}/])/(etc|usr/local|var|boot)(?![\w.-])")


class Machine(Rig):
    def setUp(self):
        super().setUp()
        for name in FOLDERS:
            (self.root / name).mkdir(parents=True, exist_ok=True)
        for name in ADMIN:
            (self.root / "admin" / name).symlink_to(HERE / "_admin.py")
        self.write("accounts/passwd", "root:x:0:0::/root:/bin/sh\n")
        self.write("accounts/group", "root:x:0:\nadm:x:4:\n")
        self.write("owners", "")
        self.write("fails", "")
        self.write("cut", "")
        path = f"{self.root / 'admin'}:{os.environ['PATH']}"
        change = patch.dict(os.environ, {"PATH": path})
        change.start()
        self.addCleanup(change.stop)

    def moved(self, text):
        """Args:
            text: a script or a unit.

        Returns:
            The same, with the folders of the system inside the made-up machine.
        """
        inside = SYSTEM.sub(rf"{self.root}/\1", text)
        return inside.replace("--root / ", f"--root {self.root} ")

    def start(self, *words):
        """Args:
            words: command and arguments.

        Returns:
            The finished process with what it said.
        """
        return subprocess.run(
            words, capture_output=True, text=True, timeout=120, check=False
        )

    def make_stage(self, place, settings, table):
        """Args:
            place: folder that becomes the stage.
            settings: name of the settings file.
            table: its content as nested dicts.
        """
        self.write(settings, toml(table))
        words = (HERE / "make_stage.sh", PROGRAM, self.root / settings, place)
        done = self.start("bash", *map(str, words))
        self.assertEqual(done.returncode, 0, done.stderr)
        for unit in (place / "units").iterdir():
            unit.write_text(self.moved(unit.read_text("utf-8")), encoding="utf-8")

    def was_there(self, names):
        """Args:
            names: files of an older version, as paths below the made-up machine.
        """
        for name in names:
            self.write(name, OLD)

    def changed(self, names):
        """Args:
            names: as given to was_there.

        Returns:
            Those that hold something else now, and everything a setup left lying about.
        """
        files = [self.root / name for name in names]
        other = [p for p in files if not p.is_file() or p.read_text("utf-8") != OLD]
        left = [p for p in self.root.rglob("*") if p.name.endswith(LEFT)]
        return other + left

    def unit(self, name):
        """Args:
            name: installed unit.

        Returns:
            Its settings; of several with one name the last.
        """
        lines = self.read(f"etc/systemd/system/{name}").splitlines()
        return dict(line.split("=", 1) for line in lines if "=" in line)

    def is_on(self, unit):
        """Args:
            unit: name of a timer.

        Returns:
            True while it runs.
        """
        return (self.root / "active" / unit).exists()

    def give(self, name, owner, group, mode):
        """Args:
            name: path below the made-up machine that exists.
            owner: its new owner.
            group: its new group.
            mode: its new mode.
        """
        path = self.root / name
        path.chmod(mode)
        table = rights.owners(self.root) | {str(path): (owner, group)}
        rights.keep(self.root, table)

    def may(self, account, name, bit):
        """Args:
            account: name of a user.
            name: path below the made-up machine.
            bit: 4 to read, 2 to write.

        Returns:
            True when he may.
        """
        return rights.may(str(self.root), account, str(self.root / name), bit)
