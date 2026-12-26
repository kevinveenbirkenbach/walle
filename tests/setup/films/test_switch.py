import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
STAND_IN = Path(__file__).with_name("programs") / "computer.sh"


class SwitchTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.programs = self.home / "programs"
        self.programs.mkdir()
        for name in ("docker", "nvidia-smi", "systemctl"):
            shutil.copy(STAND_IN, self.programs / name)
            (self.programs / name).chmod(0o755)

    def films_on(self, has_gpu):
        environment = os.environ | {
            "HOME": str(self.home), "CALLS": str(self.home / "calls"), "HAS_GPU": has_gpu,
            "PATH": f"{self.programs}{os.pathsep}{os.environ['PATH']}",
        }
        return subprocess.run(
            ["make", "-s", "films-on", f"FOLDER={self.home}/render"],
            cwd=ROOT, env=environment, capture_output=True, text=True, check=False,
        )

    def left(self):
        return {path.name for path in self.home.iterdir()} - {"programs", "calls"}

    def test_a_docker_without_the_graphics_card_switches_nothing_on(self):
        done = self.films_on("")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("install the NVIDIA Container Toolkit", done.stderr)
        self.assertEqual(self.left(), set())
        self.assertNotIn("systemctl", (self.home / "calls").read_text(encoding="utf-8"))

    def test_a_docker_with_the_graphics_card_switches_the_station_on(self):
        done = self.films_on("yes")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("systemctl --user enable --now walle-films.timer", (self.home / "calls").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
