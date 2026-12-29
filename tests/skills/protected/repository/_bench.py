import contextlib
import io
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "inner/skills/walle-account-manage/walle-repository-publish/scripts"))

import check_copies

from tests.skills.protected.repository import _servers as invented

HOUR = 3600
START = 1_800_000_000
SETTINGS = """original = "{address}"
interface = "{address}"
account = "robot"
[also]
"owner/house" = "house-original"
[exceptions]
{exceptions}
[harmless]
LICENSE = "the same everywhere"
"""


class TwoServers(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.home, self.away = invented.Server(self.root / "home"), invented.Server(self.root / "away")
        self.addCleanup(self.home.close)
        self.addCleanup(self.away.close)
        self.now = START
        self.lamp = invented.make(self.away, "robot/lamp")
        self.house = invented.make(self.away, "owner/house")
        self.copy = self.home.root / "robot" / "lamp.git"
        self.mirror()
        self.settings()

    def settings(self, exceptions=""):
        text = SETTINGS.format(address=self.away.address, exceptions=exceptions)
        (self.root / "copies.toml").write_text(text, encoding="utf-8")

    def mirror(self):
        invented.mirror(self.lamp, self.copy)
        invented.mirror(self.house, self.home.root / "robot" / "house-original.git")

    def run_check(self, *more, copies=None):
        address = f"{self.home.address}/robot" if copies is None else copies
        argv = ["--copies", address, "--memory", str(self.root / "memory" / "copies.json")]
        out, err = io.StringIO(), io.StringIO()
        clock = unittest.mock.patch.object(check_copies.time, "time", lambda: self.now)
        settings = unittest.mock.patch.object(check_copies, "SETTINGS", self.root / "copies.toml")
        with clock, settings, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = check_copies.main([*argv, *more])
        return status, out.getvalue() + err.getvalue()

    def colours(self, *more):
        """
        Returns:
            The exit code, and for each repository its colour and the rest of its line.
        """
        status, shown = self.run_check(*more)
        lines = [each.split(maxsplit=2) for each in shown.splitlines()]
        return status, {name.rstrip(":"): (colour, text) for colour, name, text in lines}

    def later(self, hours):
        self.now += hours * HOUR

    @staticmethod
    def gone(folder):
        shutil.rmtree(folder)
