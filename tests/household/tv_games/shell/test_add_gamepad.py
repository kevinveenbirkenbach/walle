from __future__ import annotations

import os
import pty
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

from tests.household.tv_games.box import ROOT

DEVICES = ROOT / "tests/household/tv_games/devices"
HOST_VARS = """applications:
  svc-virt-incus:
    services:
      incus:
        instances:
          walle-robot:
            devices:
              hotplug: []
"""
SSH = """#!/bin/bash
[ "${!#}" != true ] || exit 0
[ ! -e "$HOME/broken" ] || exit 255
cat "$HOME/$([ -e "$HOME/looked" ] && echo now || echo before)"
touch "$HOME/looked"
"""


class AddGamepadTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.walle = self.root / "walle"
        shutil.copytree(ROOT / "scripts", self.walle / "scripts")
        (self.walle / "access.yml").write_text("devices:\n  hotplug: []\n", encoding="utf-8")
        shutil.copyfile(ROOT / "inventory/config.env.example", self.walle / "config.env")
        self.host_vars = self.root / "pi.yml"
        self.host_vars.write_text(HOST_VARS, encoding="utf-8")
        (self.root / "bin").mkdir()
        (self.root / "bin/ssh").write_text(SSH, encoding="utf-8")
        (self.root / "bin/ssh").chmod(0o755)
        self.environment = {
            "PATH": f"{self.root / 'bin'}:/usr/bin:/bin",
            "HOME": str(self.root),
            "XDG_RUNTIME_DIR": str(self.root),
            "PYTHON_BIN": sys.executable,
            "CHECK_PI_VARS": str(self.host_vars),
            "INSTANCE_HOST": "walle-robot",
        }

    def add(self, now):
        """Args:
            now: the recorded devices after the owner plugged something in.

        Returns:
            Whether the command succeeded and what the owner saw in the terminal.
        """
        shutil.copyfile(DEVICES / "quiet.tsv", self.root / "before")
        shutil.copyfile(DEVICES / f"{now}.tsv", self.root / "now")
        script = str(self.walle / "scripts/household/gamepad/add.sh")
        text = Path(script).read_text(encoding="utf-8")
        Path(script).write_text(text.replace("SECONDS_TO_WAIT=120", "SECONDS_TO_WAIT=1"), encoding="utf-8")
        child, terminal = pty.fork()
        if child == 0:
            os.execve("/bin/bash", ["bash", script], self.environment)
        os.write(terminal, b"\n")
        seen = b""
        while True:
            try:
                part = os.read(terminal, 4096)
            except OSError:
                break
            if not part:
                break
            seen += part
        os.close(terminal)
        return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 0, seen.decode()

    def listed(self):
        access = yaml.safe_load((self.walle / "access.yml").read_text(encoding="utf-8"))["devices"]["hotplug"]
        incus = yaml.safe_load(self.host_vars.read_text(encoding="utf-8"))["applications"]["svc-virt-incus"]["services"]["incus"]
        return [entry["id"] for entry in access], incus["instances"]["walle-robot"]["devices"]["hotplug"]

    def test_a_gamepad_is_shown_written_and_the_deploy_is_next(self):
        good, seen = self.add("xbox-360")
        self.assertTrue(good, seen)
        self.assertEqual(self.listed(), (["045e:028e"], ["045e:028e"]))
        self.assertIn("045e:028e", seen)
        self.assertIn("make deploy-pi", seen)

    def test_a_usb_stick_is_named_and_nothing_is_written(self):
        before = self.listed()
        good, seen = self.add("stick")
        self.assertFalse(good)
        self.assertIn("0781:5583", seen)
        self.assertEqual(self.listed(), before)

    def test_nothing_plugged_in_ends_in_an_error(self):
        before = self.listed()
        self.assertFalse(self.add("quiet")[0])
        self.assertEqual(self.listed(), before)

    def test_a_pi_that_does_not_answer_ends_in_an_error(self):
        (self.root / "broken").touch()
        self.assertFalse(self.add("xbox-360")[0])

    def test_without_a_terminal_it_does_not_guess(self):
        done = subprocess.run(["bash", str(self.walle / "scripts/household/gamepad/add.sh")], env=self.environment, stdin=subprocess.DEVNULL, capture_output=True, check=False, start_new_session=True)
        self.assertNotEqual(done.returncode, 0)


if __name__ == "__main__":
    unittest.main()
