import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "pi" / "remote" / "container-start.sh"
STUB = ROOT / "tests" / "incus_stub.sh"


def _start(volumes):
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        (bin_dir / "incus").symlink_to(STUB)
        log = Path(tmp) / "calls.log"
        log.touch()
        env = os.environ | {"PATH": f"{bin_dir}:{os.environ['PATH']}", "STUB_LOG": str(log), "STUB_VOLUMES": volumes}
        result = subprocess.run(
            ["bash", str(SCRIPT), "walle-robot", "home-walle-robot", "postgres"],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        return result, log.read_text().splitlines()


class TestMissingContainer(unittest.TestCase):
    def test_a_removed_container_comes_back_from_its_deployed_project(self):
        result, calls = _start("postgres_data")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("compose --chdir /opt/compose/postgres --project postgres -- up -d", calls)

    def test_a_removed_container_without_its_volumes_is_not_started(self):
        result, calls = _start("")
        self.assertEqual(result.returncode, 1)
        self.assertFalse(any(" up -d" in call for call in calls))


if __name__ == "__main__":
    unittest.main()
