import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[1] / "scripts" / "pi" / "remote" / "container-start.sh"
STUB = HERE / "incus_stub.sh"
CONFIG = {
    "services": {
        "postgres": {
            "volumes": [
                {"type": "volume", "source": "data", "target": "/data"},
                {"type": "volume", "source": "archive", "target": "/archive"},
                {"type": "volume", "target": "/scratch"},
                {"type": "bind", "source": "/etc/ssl", "target": "/etc/ssl"},
            ]
        },
        "exporter": {},
    },
    "volumes": {
        "data": {"name": "postgres_data"},
        "archive": {"name": "wal"},
        "unused": {"name": "postgres_unused"},
    },
}


def _start(volumes):
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        (bin_dir / "incus").symlink_to(STUB)
        log = Path(tmp) / "calls.log"
        log.touch()
        env = os.environ | {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "STUB_LOG": str(log),
            "STUB_CONFIG": json.dumps(CONFIG),
            "STUB_VOLUMES": "\n".join(volumes),
        }
        result = subprocess.run(
            ["bash", str(SCRIPT), "walle-robot", "home-walle-robot", "postgres"],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        return result, log.read_text().splitlines()


def _value(words, flag):
    return words[words.index(flag) + 1] if flag in words else None


def _started(calls):
    """Args:
        calls: the commands the incus stub received, one per line.

    Returns:
        (directory, project, services) of every `up` call; a missing flag
        gives None, no service means the whole project.
    """
    started = []
    for call in calls:
        words = call.split()
        if "up" in words:
            services = [word for word in words[words.index("up") + 1 :] if not word.startswith("-")]
            started.append((_value(words, "--chdir"), _value(words, "--project"), services))
    return started


class TestMissingContainer(unittest.TestCase):
    def test_a_removed_container_comes_back_from_its_deployed_project(self):
        result, calls = _start(["postgres_data", "wal"])
        self.assertEqual(result.returncode, 0, result.stdout)
        [(directory, project, services)] = _started(calls)
        self.assertEqual(("/opt/compose/postgres", "postgres"), (directory, project))
        self.assertIn(services, ([], ["postgres"]))

    def test_a_removed_container_is_not_started_while_one_of_its_volumes_is_gone(self):
        for present in ([], ["postgres_data"], ["wal"], ["data", "archive"], ["postgres_unused"]):
            with self.subTest(present=present):
                result, calls = _start(present)
                self.assertEqual(result.returncode, 1)
                self.assertEqual([], _started(calls))


if __name__ == "__main__":
    unittest.main()
