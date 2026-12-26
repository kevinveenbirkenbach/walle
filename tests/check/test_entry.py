import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


class Entry(unittest.TestCase):
    def test_a_strict_shell_does_not_close_the_files_of_the_test_run(self):
        with tempfile.TemporaryDirectory() as folder:
            made = Path(folder) / "made"
            program = Path(folder) / "python"
            program.symlink_to(HERE / "made.sh")
            lines = (ROOT / "inventory/config.env.example").read_text(encoding="utf-8").splitlines()
            settings = {line.split("=")[0]: "unused" for line in lines if not line.startswith("#")}
            settings |= {"PI_HOST": "walle", "INSTANCE_HOST": "walle-robot", "INCUS_REMOTE": "walle", "PI_ADMIN_USER": "admin"}
            settings |= {"PI_ADDRESS": "192.0.2.10", "DOMAIN_PRIMARY": "walle.example", "HERMES_FQDN": "walle.example"}
            settings |= {"PYTHON_BIN": str(program), "MADE": str(made)}
            command = ["bash", str(ROOT / "scripts/check/test.sh")]
            subprocess.run(command, env=os.environ | settings, umask=0o077, check=True, capture_output=True)
            self.assertEqual(made.stat().st_mode & 0o044, 0o044)
