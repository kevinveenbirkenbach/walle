import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GREEN = "walle : ok=1 changed=0 unreachable=0 failed=0\n"
FIRST_STEP = {"pi": "ssh", "instance": "incus"}
HOSTS = {"pi": "walle", "instance": "walle-robot"}
HOME = {"HOME_HOST": "home", "HOME_IPV4": "192.0.2.11", "HOME_PI_RESERVE_MB": "1024"}
BROKEN = 1


class DeployCheck(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name in ("bin", "logs", "host_vars"):
            (self.root / name).mkdir()
        for name in ("python", "ssh", "incus", "infinito"):
            (self.root / "bin" / name).symlink_to(HERE / "deploy_stub.sh")
        for name in HOSTS.values():
            (self.root / "host_vars" / f"{name}.yml").write_text("{}\n")
        (self.root / "logs" / "deploy-walle.log").write_text(GREEN)
        self.inventory_file = self.root / "servers.yml"

    def deploy(self, script, check, rest):
        """Args:
            script: a script below scripts, without its ending.
            check: exit code of the inventory check.
            rest: exit code of every other program.

        Returns:
            Exit status and the programs that were called, one line each.
        """
        log = self.root / "calls.log"
        log.write_text("")
        settings = {}
        for line in (ROOT / "inventory/config.env.example").read_text().splitlines():
            if not line.startswith("#"):
                settings[line.split("=")[0]] = "unused"
        settings |= {
            "PI_HOST": HOSTS["pi"],
            "INSTANCE_HOST": HOSTS["instance"],
            "PI_ADDRESS": "192.0.2.10",
            "PI_ADMIN_USER": "admin",
            "DOMAIN_PRIMARY": "walle.example",
            "HERMES_FQDN": "walle.example",
            "INCUS_REMOTE": "walle",
            "INVENTORY_DIR": str(self.root),
            "INVENTORY_FILE": str(self.inventory_file),
            "LOG_DIR": str(self.root / "logs"),
            "PYTHON_BIN": str(self.root / "bin" / "python"),
            "STUB_LOG": str(log),
            "STUB_CHECK": str(check),
            "STUB_REST": str(rest),
            "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}",
        } | HOME
        done = subprocess.run(
            ["bash", str(ROOT / "scripts" / f"{script}.sh")],
            env=os.environ | settings,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
        )
        return done.returncode, log.read_text().splitlines()

    def test_an_inventory_wider_than_the_access_list_is_not_deployed(self):
        for script in FIRST_STEP:
            with self.subTest(script):
                status, calls = self.deploy(f"deploy/{script}", 1, BROKEN)
                self.assertNotEqual(status, 0)
                self.assertEqual([call.split()[0] for call in calls], ["python"])

    def test_the_check_reads_only_the_deployed_file_and_the_deploy_goes_on(self):
        for script, program in FIRST_STEP.items():
            with self.subTest(script):
                _, calls = self.deploy(f"deploy/{script}", 0, BROKEN)
                words = calls[0].split()
                files = {
                    name: words[words.index(f"--{name}") + 1]
                    for name in HOSTS
                    if f"--{name}" in words
                }
                path = str(self.root / "host_vars" / f"{HOSTS[script]}.yml")
                self.assertEqual(files, {script: path})
                self.assertEqual(calls[1].split()[0], program)

    def test_an_inventory_file_elsewhere_stops_before_any_step(self):
        self.inventory_file = self.root / "logs" / "servers.yml"
        for script in FIRST_STEP:
            with self.subTest(script):
                status, calls = self.deploy(f"deploy/{script}", 0, BROKEN)
                self.assertNotEqual(status, 0)
                self.assertEqual(calls, [])

    def test_the_box_of_the_smart_home_is_checked_before_every_deploy_of_the_pi(self):
        live = self.root / "home"
        live.mkdir()
        for name in ("stick.yml", "lan.yml", "zigbee-network.json"):
            (live / name).write_text("{}\n")
        self.inventory_file.write_text("{}\n")
        (self.root / "host_vars" / "home.yml").write_text("ansible_connection: x\n")
        (self.root / "logs" / "deploy-home.log").write_text(GREEN.replace("walle", "home"))
        for script in ("deploy/pi", "household/home/deploy", "household/home/restore"):
            with self.subTest(script):
                status, calls = self.deploy(script, 1, 0)
                self.assertNotEqual(status, 0)
                words = calls[-1].split()
                self.assertEqual(words[words.index("--home-host") + 1], "home")
                self.assertEqual(words[words.index("--home-lan") + 1], str(live / "lan.yml"))


if __name__ == "__main__":
    unittest.main()
