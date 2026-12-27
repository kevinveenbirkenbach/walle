import shutil
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

from tests.pi.host._control_host import ROOT, ControlHost

HOSTS = "all: {hosts: {walle: {ansible_host: 192.0.2.10}}}\n"
ARGUMENTS = (
    ("two words", "a;b", ""),
    ("it's", 'the "robot"', "a\\nb", "end\\"),
    ("\\N{x}", "\\'", "a\\=b", "\\x27;id;\\x27\\="),
    ("$HOME `id`", "*", "# end"),
    ("{{ 1 + 1 }} {% x %} {# y #}", "creates=/"),
)


@unittest.skipUnless(find_spec("ansible"), "ansible is not installed, so nothing carries the arguments")
class Run(ControlHost):
    def setUp(self):
        super().setUp()
        for name in ("ssh", "sudo"):
            self.program(name, "_runs_here.py")
        live = self.root / "inventory" / "live"
        live.mkdir(parents=True)
        (live / "servers.yml").write_text(HOSTS, encoding="utf-8")
        (live / ".password").write_text("vault password of the test", encoding="utf-8")
        shutil.copy(ROOT / "tests/household/selfcare/setup/say_back.sh", self.root / "scripts/pi/remote")
        self.settings |= {
            "ANSIBLE_BIN": str(Path(sys.executable).parent / "ansible"),
            "ANSIBLE_SSH_TRANSFER_METHOD": "piped",
            "PYTHON_BIN": sys.executable,
        }

    def test_every_argument_arrives_on_the_pi_as_it_was_given(self):
        for arguments in ARGUMENTS:
            with self.subTest(arguments):
                done = self.call("pi/run", "say_back", *arguments)
                self.assertEqual(done.returncode, 0, done.stdout)
                said = (self.root / "said").read_text(encoding="utf-8").splitlines()
                self.assertEqual(said, ["walle-robot", "home-walle-robot", *arguments])

    def test_a_script_runs_when_the_disk_of_the_pi_takes_nothing(self):
        home = self.root / "home-on-the-pi"
        home.mkdir()
        (home / ".ansible").write_text("")
        self.settings["PI_HOME"] = str(home)
        done = self.call("pi/run", "say_back", "off")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual((self.root / "said").read_text(encoding="utf-8").splitlines(), ["walle-robot", "home-walle-robot", "off"])


if __name__ == "__main__":
    unittest.main()
