import subprocess
import sys
import time

from . import ROOT
from .rig import Rig

FEEL = ROOT / "inner" / "skills" / "home" / "selfcare" / "scripts" / "feel.py"


class Feel(Rig):
    def setUp(self):
        super().setUp()
        self.now = int(time.time())

    def feel(self, *words):
        """Args:
            words: arguments of the script.

        Returns:
            Exit status and standard output.
        """
        done = subprocess.run(
            [sys.executable, str(FEEL), *words],
            capture_output=True,
            text=True,
            check=False,
        )
        return done.returncode, done.stdout

    def path(self):
        """Returns:
            The file the watcher wrote.
        """
        return str(self.root / "run/walle/selfcare.json")

    def test_tells_what_the_watcher_wrote(self):
        self.minute(61.5)
        status, said = self.feel(self.path())
        self.assertEqual(status, 0)
        self.assertIn("61.5", said)
        self.assertIn("3000", said)

    def test_a_silent_sensor_is_no_number(self):
        (
            self.root / "sys/devices/platform/cooling_fan/hwmon/hwmon3/fan1_input"
        ).unlink()
        self.minute(45)
        status, said = self.feel(self.path())
        self.assertEqual(status, 0)
        self.assertNotIn("None", said)

    def test_says_nothing_about_old_missing_or_broken_values(self):
        self.assertNotEqual(self.feel(self.path())[0], 0)
        self.now -= 600
        self.minute(50)
        self.assertEqual(self.feel(self.path()), (1, ""))
        self.write("run/walle/selfcare.json", "{}")
        self.assertEqual(self.feel(self.path()), (1, ""))
        self.assertEqual(self.feel()[0], 2)
