import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.pi.grow import REPO

HERE = Path(__file__).resolve().parent
KEYS = (REPO / "scripts/config.sh").read_text(encoding="utf-8").partition("WALLE_CONFIG_KEYS=(")[2].partition(")")[0]
TRICKS = ("email", "matrix; touch marker", "$(shell touch marker)", "$$(touch marker)", "`touch marker`", "-x")


class Desk(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.desk = Path(folder.name)
        ssh = self.desk / "ssh"
        shutil.copy(Path(__file__).parent / "ssh_stub.sh", ssh)
        ssh.chmod(0o755)
        ansible = self.desk / "ansible"
        ansible.write_bytes((HERE / "ansible_stub.sh").read_bytes())
        ansible.chmod(0o755)
        own = {"DESK": str(self.desk), "PATH": f"{self.desk}:{os.environ['PATH']}", "LOG_DIR": str(self.desk / "log")}
        own |= {"INFINITO_DIR": str(self.desk), "ANSIBLE_BIN": str(ansible), "INSTANCE_HOST": "walle-robot"}
        own |= {"PI_ADDRESS": "192.0.2.10", "PYTHON_BIN": sys.executable}
        self.around = os.environ | dict.fromkeys(KEYS.split(), "home") | own

    def make(self, *words):
        """Args:
            words: what the owner types after make.

        Returns:
            Whether it went well, and what it says.
        """
        done = subprocess.run(["make", *words], cwd=REPO, env=self.around, capture_output=True, text=True, check=False)
        return done.returncode == 0, done.stdout + done.stderr

    def calls(self):
        """Returns:
            What ran on the Pi, each call as its script and the arguments.
        """
        trace = self.desk / "calls"
        if not trace.exists():
            return []
        calls = [shlex.split(json.loads(line)["_raw_params"]) for line in trace.read_text().splitlines()]
        return [[script.partition("/remote/")[2], *words] for script, *words in calls]

    def test_on_brings_the_whole_program_and_starts_it(self):
        well, _ = self.make("grow-on", "NEWS=telegram")
        self.assertEqual((True, [["household/grow/on.sh", "walle-robot", "home", "telegram"]]), (well, self.calls()))
        for part in ("walle_guard/guard.py", "walle_grow/state.py", "units/grow.timer", "settings.toml", "places.toml"):
            self.assertTrue((self.desk / "new" / part).is_file(), part)
        self.assertEqual([], list((self.desk / "new").rglob("__pycache__")))

    def test_on_without_a_messenger_leaves_the_question_to_the_pi(self):
        self.assertTrue(self.make("grow-on")[0])
        self.assertEqual([["household/grow/on.sh", "walle-robot", "home", ""]], self.calls())

    def test_a_value_that_is_no_messenger_reaches_neither_a_shell_nor_the_pi(self):
        for trick in TRICKS:
            with self.subTest(trick):
                self.assertFalse(self.make("grow-on", f"NEWS={trick}")[0])
                self.assertEqual([], self.calls())
        self.assertFalse((REPO / "marker").exists())

    def test_off_runs_on_the_pi_and_a_refusal_is_seen(self):
        self.assertTrue(self.make("grow-off")[0])
        self.assertEqual([["household/grow/off.sh", "walle-robot", "home"]], self.calls())
        (self.desk / "refuses").touch()
        self.assertFalse(self.make("grow-off")[0])

    def test_status_shows_the_page_of_the_pi_and_nothing_of_ansible(self):
        (self.desk / "page").write_text("Growing is on.\n\nLive:\n  your main\n")
        well, said = self.make("--silent", "grow-status")
        self.assertEqual((True, "Growing is on.\n\nLive:\n  your main\n"), (well, said))

    def test_status_without_an_answer_fails(self):
        self.assertFalse(self.make("grow-status")[0])
