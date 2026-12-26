import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GREEN = "{} : ok=1 changed=0 unreachable=0 failed=0\n"
BOX = "incus exec walle:walle-robot --project unused --"
BEGIN = f"{BOX} systemd-run --quiet --collect --unit=walle-deploy"
END = f"{BOX} systemctl stop walle-deploy*"


class DeployHold(unittest.TestCase):
    def deploy(self, recap):
        """Args:
            recap: last line the deploy prints.

        Returns:
            Exit status and the programs that were called, one line each.
        """
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in ("bin", "logs", "host_vars"):
            (root / name).mkdir()
        for name in ("python", "ssh", "incus", "infinito"):
            (root / "bin" / name).symlink_to(HERE / "_box_stub.py")
        (root / "host_vars" / "walle-robot.yml").write_text("{}\n")
        (root / "logs" / "deploy-walle.log").write_text(GREEN.format("walle"))
        lines = (ROOT / "inventory/config.env.example").read_text().splitlines()
        names = [line.split("=")[0] for line in lines if not line.startswith("#")]
        settings = dict.fromkeys(names, "unused") | {
            "PI_HOST": "walle",
            "INSTANCE_HOST": "walle-robot",
            "PI_ADDRESS": "192.0.2.10",
            "PI_ADMIN_USER": "admin",
            "DOMAIN_PRIMARY": "walle.example",
            "HERMES_FQDN": "walle.example",
            "HOSTS_SELF_RESOLVE": "true",
            "INCUS_REMOTE": "walle",
            "INCUS_SOCKET": str(root / "incus.sock"),
            "INFINITO_BIN": "infinito",
            "INFINITO_DIR": str(root),
            "INSTANCE_WAIT": "5",
            "INVENTORY_DIR": str(root),
            "INVENTORY_FILE": str(root / "servers.yml"),
            "LOG_DIR": str(root / "logs"),
            "PYTHON_BIN": "python",
            "STUB_LOG": str(root / "calls.log"),
            "STUB_RECAP": recap,
            "PATH": f"{root / 'bin'}:{os.environ['PATH']}",
        }
        done = subprocess.run(
            ["bash", str(ROOT / "scripts/deploy/instance.sh")],
            env=os.environ | settings,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=60,
        )
        return done.returncode, (root / "calls.log").read_text().splitlines()

    def test_the_watcher_knows_of_the_deploy_from_its_begin_to_its_end(self):
        for recap, status in ((GREEN.format("walle-robot"), 0), ("it broke", 1)):
            with self.subTest(recap):
                code, calls = self.deploy(recap)
                self.assertEqual(code, status)
                (begin,) = [n for n, call in enumerate(calls) if call.startswith(BEGIN)]
                (work,) = [
                    n for n, call in enumerate(calls) if call.startswith("infinito")
                ]
                self.assertLess(begin, work)
                self.assertEqual(calls[-1], END)


if __name__ == "__main__":
    unittest.main()
