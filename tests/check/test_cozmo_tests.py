import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check" / "cozmo_tests.sh"
PYTHON = Path(__file__).with_name("programs") / "python.sh"
FILES = ("test_one.py", "seat/test_two.py", "service/robot/test_three.py")


class EveryCozmoTest(unittest.TestCase):
    def setUp(self):
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        for name in (*FILES, "seat/helper.py"):
            self.write(f"tests/household/cozmo/{name}", "")
        (self.room / "bin").mkdir()
        shutil.copy(PYTHON, self.room / "bin" / "python")
        (self.room / "bin" / "python").chmod(0o755)

    def write(self, name, text):
        path = self.room / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def run_it(self):
        around = os.environ | {"PATH": f"{self.room / 'bin'}:{os.environ['PATH']}"}
        return subprocess.run(["bash", str(SCRIPT)], cwd=self.room, env=around, capture_output=True, check=False).returncode

    def ran(self):
        return sorted((self.room / "ran").read_text(encoding="utf-8").splitlines())

    def test_each_test_file_runs_once_and_nothing_else(self):
        self.assertEqual(self.run_it(), 0)
        self.assertEqual(self.ran(), sorted(f"-m unittest tests/household/cozmo/{name}" for name in FILES))

    def test_one_red_file_makes_the_run_red_and_the_others_still_run(self):
        self.write("tests/household/cozmo/seat/test_broken.py", "")
        self.assertNotEqual(self.run_it(), 0)
        self.assertEqual(len(self.ran()), len(FILES) + 1)


if __name__ == "__main__":
    unittest.main()
