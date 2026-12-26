import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


class ControlHost(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copytree(ROOT / "scripts", self.root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(ROOT / "inventory/config.env.example", self.root / "config.env")
        for name in ("bin", "logs"):
            (self.root / name).mkdir()
        self.settings = {
            "HOME": str(self.root),
            "INFINITO_DIR": str(self.root),
            "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}",
            "XDG_RUNTIME_DIR": str(self.root),
        }

    def program(self, name, stub):
        """Args:
            name: program the scripts call.
            stub: file beside this one that answers instead.
        """
        (self.root / "bin" / name).symlink_to(HERE / stub)

    def call(self, script, *arguments):
        """Args:
            script: a script below scripts, without its ending.
            arguments: what it is called with.

        Returns:
            The finished run.
        """
        return subprocess.run(
            ["bash", str(self.root / "scripts" / f"{script}.sh"), *arguments],
            env=self.settings,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
