import copy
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
            "container_name": "postgres",
            "volumes": [
                {"type": "volume", "source": "data", "target": "/data"},
                {"type": "volume", "source": "archive", "target": "/archive"},
                {"type": "bind", "source": "/etc/ssl", "target": "/etc/ssl"},
            ],
        },
        "exporter": {},
    },
    "volumes": {
        "data": {"name": "postgres_data"},
        "archive": {"name": "wal"},
        "unused": {"name": "postgres_unused"},
    },
}


def _start(volumes, config):
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        (bin_dir / "incus").symlink_to(STUB)
        log = Path(tmp) / "calls.log"
        log.touch()
        env = os.environ | {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "STUB_LOG": str(log),
            "STUB_CONFIG": json.dumps(config),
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
        gives None.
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
        result, calls = _start(["postgres_data", "wal"], CONFIG)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(
            [("/opt/compose/postgres", "postgres", ["postgres"])], _started(calls)
        )

    def test_the_service_is_found_by_the_name_of_its_container(self):
        for other in ({"container_name": "postgres-exporter"}, {}):
            with self.subTest(other=other):
                config = copy.deepcopy(CONFIG)
                database = config["services"].pop("postgres")
                config["services"] = {"postgres": other, "db": database}
                _, calls = _start(["postgres_data", "wal"], config)
                self.assertEqual([["db"]], [services for _, _, services in _started(calls)])

    def test_a_project_without_the_container_starts_nothing(self):
        for service in ({"container_name": "another"}, {}):
            with self.subTest(service=service):
                config = copy.deepcopy(CONFIG)
                config["services"]["postgres"] = service
                result, calls = _start(["postgres_data", "wal"], config)
                self.assertEqual((result.returncode, _started(calls)), (1, []))

    def test_a_volume_without_a_name_is_told_and_nothing_starts(self):
        config = copy.deepcopy(CONFIG)
        config["services"]["postgres"]["volumes"].append(
            {"type": "volume", "target": "/nameless"}
        )
        result, calls = _start(["postgres_data", "wal"], config)
        self.assertEqual((result.returncode, _started(calls)), (1, []))
        self.assertIn("/nameless", result.stdout)

    def test_a_removed_container_is_not_started_while_one_of_its_volumes_is_gone(self):
        for present in ([], ["postgres_data"], ["wal"], ["data", "archive"], ["postgres_unused"]):
            with self.subTest(present=present):
                result, calls = _start(present, CONFIG)
                self.assertEqual(result.returncode, 1)
                self.assertEqual([], _started(calls))


if __name__ == "__main__":
    unittest.main()
