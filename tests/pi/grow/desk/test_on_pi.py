import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.pi.grow import REPO

HERE = Path(__file__).resolve().parent
SCRIPTS = REPO / "scripts/pi/remote/household/grow"
SKILL = REPO / "inner/skills/care/walle-skill-grow"
PLACES = ("/usr/local/lib/", "/etc/", "/var/lib/")
BOX = ("walle-robot", "home-walle-robot")
OFF = "walle_guard off "


class OnPi(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.pi = Path(folder.name)
        (self.pi / "etc/systemd/system").mkdir(parents=True)
        (self.pi / "var/lib").mkdir(parents=True)
        self.lib = self.pi / "usr/local/lib/walle-grow"
        for name in ("systemctl", "python3", "sync"):
            shutil.copy(HERE / "pi_stub.sh", self.pi / name)
            (self.pi / name).chmod(0o755)
        for name in ("on", "off"):
            text = (SCRIPTS / f"{name}.sh").read_text(encoding="utf-8")
            for place in PLACES:
                text = text.replace(place, f"{self.pi}{place}")
            (self.pi / f"{name}.sh").write_text(text, encoding="utf-8")
        self.stage()

    def stage(self):
        """Returns:
            Nothing; the desk of the owner sent the program.
        """
        new = self.lib.with_name("walle-grow.new")
        shutil.rmtree(new, ignore_errors=True)
        for part in (SKILL / "walle_grow", REPO / "scripts/pi/grow/walle_guard", REPO / "scripts/pi/grow/units"):
            shutil.copytree(part, new / part.name, ignore=shutil.ignore_patterns("__pycache__"))
        for page in (SKILL / "places.toml", REPO / "scripts/pi/grow/settings.toml"):
            shutil.copy(page, new)

    def run_on_pi(self, name, *more):
        """Args:
            name: on or off.
            more: its last arguments.

        Returns:
            Whether it went well.
        """
        around = os.environ | {"PI": str(self.pi), "PATH": f"{self.pi}:{os.environ['PATH']}", "REAL_PYTHON": sys.executable}
        words = ["bash", str(self.pi / f"{name}.sh"), *BOX, *more]
        done = subprocess.run(words, env=around, capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode != 0, "FAIL: " in done.stdout, done.stdout + done.stderr)
        return done.returncode == 0

    def calls(self, part):
        """Args:
            part: a part of a call.

        Returns:
            Every call with it.
        """
        return [line for line in (self.pi / "calls").read_text().splitlines() if part in line]

    def breaks(self, part):
        """Args:
            part: a part of the calls that fail from now on.
        """
        (self.pi / "broken").write_text(part)

    def test_on_puts_program_places_and_units_there_and_starts_the_timer(self):
        self.assertTrue(self.run_on_pi("on", "matrix"))
        self.assertEqual((True, True), ((self.lib / "walle_guard/guard.py").is_file(), (self.pi / "timer").exists()))
        self.assertEqual({"walle-grow.service", "walle-grow.timer"}, {unit.name for unit in (self.pi / "etc/systemd/system").iterdir()})
        said = self.calls("walle_guard on ")[0]
        self.assertTrue(all(word in said for word in (*BOX, f"--settings {self.lib}", "--news matrix")), said)
        self.assertEqual({"places.toml", "settings.toml"}, {page.name for page in self.lib.glob("*.toml")})

    def test_when_on_fails_the_timer_is_as_it_was(self):
        self.breaks("walle_guard on ")
        self.assertFalse(self.run_on_pi("on", ""))
        self.assertFalse((self.pi / "timer").exists())
        self.stage()
        (self.pi / "timer").touch()
        self.assertFalse(self.run_on_pi("on", ""))
        self.assertTrue((self.pi / "timer").exists())

    def test_off_stops_the_timer_before_it_brings_him_back(self):
        self.run_on_pi("on", "matrix")
        self.assertTrue(self.run_on_pi("off"))
        self.assertFalse((self.pi / "timer").exists())
        order = [line for line in self.calls("walle") if OFF in line or "disable" in line or "stop walle-grow.service" in line]
        self.assertEqual([0, 1, 2], [index for index, part in enumerate(("disable", "stop", OFF)) if part in order[-3 + index]])

    def test_off_says_so_when_he_is_not_back_and_the_timer_stays_off(self):
        self.run_on_pi("on", "matrix")
        self.breaks(OFF)
        self.assertFalse(self.run_on_pi("off"))
        self.assertFalse((self.pi / "timer").exists())

    def test_off_works_after_on_was_cut_off_between_the_old_and_the_new_program(self):
        self.run_on_pi("on", "matrix")
        self.lib.rename(self.lib.with_name("walle-grow.old"))
        self.assertTrue(self.run_on_pi("off"))
        self.assertTrue((self.lib / "walle_guard").is_dir())
        self.assertEqual(1, len(self.calls(OFF)))

    def test_the_new_program_is_on_the_disk_before_the_old_one_goes(self):
        self.run_on_pi("on", "matrix")
        self.assertEqual(1, len(self.calls("sync before")))

    def test_off_works_after_on_was_cut_off_twice_wherever_the_second_time(self):
        self.run_on_pi("on", "matrix")
        whole = (self.pi / "on.sh").read_text(encoding="utf-8").splitlines()
        ends = [number for number, line in enumerate(whole) if line.startswith(("mv ", "rm ", "[ ! -d"))]
        for end in (ends[1], *ends):
            with self.subTest(whole[end]):
                self.stage()
                self.cut_on(whole, ends[1])
                self.stage()
                self.cut_on(whole, end)
                self.assertTrue(self.run_on_pi("off"))
                self.assertTrue((self.lib / "walle_guard/guard.py").is_file())

    def cut_on(self, whole, end):
        """Args:
            whole: the lines of on.sh.
            end: number of the last line that runs.
        """
        (self.pi / "cut.sh").write_text("\n".join([*whole[: end + 1], ""]), encoding="utf-8")
        around = os.environ | {"PI": str(self.pi), "PATH": f"{self.pi}:{os.environ['PATH']}", "REAL_PYTHON": sys.executable}
        subprocess.run(["bash", str(self.pi / "cut.sh"), *BOX, "matrix"], env=around, capture_output=True, check=False)

    def test_off_goes_on_when_the_timer_is_gone(self):
        self.run_on_pi("on", "matrix")
        self.breaks("systemctl")
        self.assertTrue(self.run_on_pi("off"))
        self.assertEqual(1, len(self.calls(OFF)))

    def test_off_says_so_when_it_was_never_on(self):
        self.assertFalse(self.run_on_pi("off"))
