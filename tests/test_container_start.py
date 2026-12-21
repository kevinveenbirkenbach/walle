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


def _started(calls):
    """Args:
        calls: the commands the incus stub received, one per line.

    Returns:
        (directory, project) of every compose project the script brought up.
    """
    started = []
    for call in calls:
        words = call.split()
        if "up" not in words or "--chdir" not in words or "--project" not in words:
            continue
        started.append((words[words.index("--chdir") + 1], words[words.index("--project") + 1]))
    return started


class TestMissingContainer(unittest.TestCase):
    def test_a_removed_container_comes_back_from_its_deployed_project(self):
        result, calls = _start("postgres_data")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual([("/opt/compose/postgres", "postgres")], _started(calls))

    def test_a_removed_container_without_its_volumes_is_not_started(self):
        result, calls = _start("")
        self.assertEqual(result.returncode, 1)
        self.assertEqual([], _started(calls))


if __name__ == "__main__":
    unittest.main()
