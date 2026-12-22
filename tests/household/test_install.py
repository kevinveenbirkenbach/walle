import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from . import HOME

INSTALL = HOME / "daily-life" / "install.sh"
SECRET = ("daily-life.env", "daily-life.toml", "walle-guest.toml")


DOCKER = """#!/bin/sh
[ "$1 $2 $3 $4 $5" = "exec -i --user hermes box" ] || exit 9
shift 5
exec "$@"
"""
HERMES = """#!/bin/sh
for last; do :; done
file="${last#MEDIA:}"
{ echo "$@"; cat "$file"; echo; echo "$file"; } >"$OUT"
"""


def install(*arguments):
    return subprocess.run(["bash", str(INSTALL), *arguments], capture_output=True, text=True, check=False)


class TestInstall(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_both_commands_start_and_the_settings_are_closed(self):
        self.assertEqual(0, install(str(self.root)).returncode)
        for name in ("daily-life", "walle-guest"):
            done = subprocess.run([self.root / "usr/local/bin" / name, "--help"], cwd=self.root, capture_output=True, text=True, check=False)
            self.assertEqual(0, done.returncode, done.stderr)
        for name in SECRET:
            self.assertEqual(0o600, stat.S_IMODE((self.root / "etc/walle" / name).stat().st_mode))

    def test_the_keeper_starts_with_the_box(self):
        self.assertEqual(0, install(str(self.root)).returncode)
        link = self.root / "etc/systemd/system/sysinit.target.wants/walle-guest.service"
        self.assertIn("ExecStart=", link.read_text(encoding="utf-8"))

    def test_other_services_still_reach_their_own_settings(self):
        install(str(self.root))
        self.assertEqual(0o755, stat.S_IMODE((self.root / "etc/walle").stat().st_mode))

    def test_a_second_run_keeps_the_settings_and_drops_old_code(self):
        install(str(self.root))
        settings = self.root / "etc/walle/daily-life.toml"
        settings.write_text("mine", encoding="utf-8")
        old = self.root / "usr/local/lib/walle/daily_life/old.py"
        old.touch()
        self.assertEqual(0, install(str(self.root)).returncode)
        self.assertEqual("mine", settings.read_text(encoding="utf-8"))
        self.assertFalse(old.exists())

    def test_code_from_the_current_folder_never_runs(self):
        install(str(self.root))
        trap = self.root / "json.py"
        trap.write_text("open('trapped', 'w').close()", encoding="utf-8")
        subprocess.run([self.root / "usr/local/bin/daily-life", "--help"], cwd=self.root, capture_output=True, check=False)
        self.assertFalse((self.root / "trapped").exists())

    def test_the_installer_runs_nothing_from_the_current_folder(self):
        (self.root / "tomllib.py").write_text("open('trapped', 'w').close()", encoding="utf-8")
        subprocess.run(["bash", str(INSTALL), str(self.root)], cwd=self.root, capture_output=True, check=False)
        self.assertFalse((self.root / "trapped").exists())

    def test_a_missing_root_is_an_error(self):
        self.assertEqual(1, install().returncode)
        self.assertEqual(1, install(str(self.root / "nowhere")).returncode)


class TestAttach(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name, text in {"docker": DOCKER, "hermes": HERMES}.items():
            program = self.root / name
            program.write_text(text, encoding="utf-8")
            program.chmod(0o755)

    def attach(self, *words):
        environ = {**os.environ, "PATH": f"{self.root}:{os.environ['PATH']}", "OUT": str(self.root / "out")}
        command = ["bash", str(HOME / "daily-life" / "attach.sh"), *words]
        return subprocess.run(command, input="Therapy", env=environ, capture_output=True, text=True, check=False)

    def test_the_text_travels_as_a_file_and_leaves_nothing_behind(self):
        self.assertEqual(0, self.attach("box", "matrix:!nick:example.org").returncode)
        words, text, kept = (self.root / "out").read_text(encoding="utf-8").splitlines()
        self.assertNotIn("Therapy", words)
        self.assertIn("--to matrix:!nick:example.org", words)
        self.assertEqual("Therapy", text)
        self.assertFalse(Path(kept).exists())

    def test_a_message_that_does_not_go_out_is_an_error(self):
        (self.root / "hermes").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        self.assertNotEqual(0, self.attach("box", "matrix:!nick:example.org").returncode)
        self.assertNotEqual(0, self.attach("box").returncode)
