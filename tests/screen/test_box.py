from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.screen import bench

BOX = bench.REPO / "scripts" / "screen" / "box"
PACKAGE = bench.REPO / "scripts" / "screen"
GROUP_UMASK = 0o002


def unit(name: str) -> tuple[dict[str, str], list[str]]:
    """Args:
        name: a unit file of the box.

    Returns:
        Its environment and the words of its start command.
    """
    environment: dict[str, str] = {}
    words: list[str] = []
    for line in (BOX / name).read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key == "Environment":
            variable, _, content = value.partition("=")
            environment[variable] = content
        if key == "ExecStart":
            words = shlex.split(value)
    return environment, words


class Installed(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.tree = self.folder / "lib"
        shutil.copytree(PACKAGE, self.tree / "scripts" / "screen", ignore=shutil.ignore_patterns("__pycache__"))
        (self.tree / "scripts" / "__init__.py").write_text("", encoding="utf-8")
        self.tools = self.folder / "tools"
        self.tools.mkdir()
        self.tool("python3", f'PYTHONPATH={shlex.quote(str(self.tree))} exec {shlex.quote(sys.executable)} "$@"')
        self.tool("cage", 'shift\nexec "$@"')

    def tool(self, name: str, body: str) -> None:
        path = self.tools / name
        path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        path.chmod(0o755)

    def start(self, words: list[str], environment: dict[str, str]) -> None:
        clean = {**environment, "PATH": f"{self.tools}:{os.environ['PATH']}", "WALLE_SCREEN_CONFIG": str(self.folder / "missing.env")}
        subprocess.run(words, env=clean, umask=GROUP_UMASK, capture_output=True, timeout=30, check=False)

    def caches(self) -> list[Path]:
        return sorted(self.tree.rglob("__pycache__"))


class Bytecode(Installed):
    def test_director_start_leaves_no_bytecode_behind(self) -> None:
        environment, words = unit("director.service")
        self.start([str(self.tools / "python3"), *words[1:]], environment)
        self.assertEqual(self.caches(), [])

    def test_kiosk_start_leaves_no_bytecode_behind(self) -> None:
        environment, _ = unit("kiosk.service")
        settings = {"SCREEN_CONNECTOR": str(self.folder / "none*"), "SCREEN_BACKENDS": "headless", "SCREEN_SEAT": "noop"}
        self.start(["bash", str(BOX / "kiosk.sh")], {**environment, **settings})
        self.assertEqual(self.caches(), [])

    def test_command_leaves_no_bytecode_behind(self) -> None:
        self.start(["bash", str(BOX / "command.sh")], {})
        self.assertEqual(self.caches(), [])

    def test_the_starts_really_load_the_package(self) -> None:
        self.start([sys.executable, "-P", "-m", "scripts.screen.cli"], {"PYTHONPATH": str(self.tree)})
        self.assertNotEqual(self.caches(), [])
