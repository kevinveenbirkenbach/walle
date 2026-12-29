import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.check.needed._origin import Origin

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[2] / "scripts/check/home/tests.sh"
IMAGE = "ghcr.io/home-assistant/home-assistant:2026.7"


class LiveHomeTests(unittest.TestCase):
    def test_a_fresh_checkout_without_settings_starts_the_live_tests_with_the_image(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("python", "docker"):
                shutil.copy(HERE / "noted.sh", Path(folder) / name)
                (Path(folder) / name).chmod(0o755)
            around = {"HOME": folder, "PATH": f"{folder}:{os.environ['PATH']}", "HOME_LIVE_IMAGE": IMAGE}
            done = subprocess.run(["bash", str(SCRIPT)], env=around, capture_output=True, text=True, timeout=30, check=False)
            ran = Path(folder) / "ran"
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(
                ran.read_text(encoding="utf-8").splitlines(),
                [f"docker info {IMAGE}", f"python -m unittest discover -v -s tests/household/home/live -t . {IMAGE}"],
            )


class HomeNeeded(Origin):
    step = "home"

    def test_a_change_of_the_smart_home_starts_the_live_tests(self):
        self.merged("docs/page.md", "scripts/household/home/part")
        self.assertEqual(self.needed("pull_request"), "needed=true")

    def test_a_change_beside_the_smart_home_does_not(self):
        self.merged("docs/page.md", "scripts/household/voice/part")
        self.assertEqual(self.needed("pull_request"), "needed=false")


del Origin


if __name__ == "__main__":
    unittest.main()
