from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.household.screen import bench

BOX = bench.REPO / "scripts" / "household" / "screen" / "box"
PACKAGE = bench.REPO / "scripts" / "household" / "screen"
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
        shutil.copytree(PACKAGE, self.tree / "scripts" / "household" / "screen", ignore=shutil.ignore_patterns("__pycache__"))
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
        self.start([sys.executable, "-P", "-m", "scripts.household.screen.cli"], {"PYTHONPATH": str(self.tree)})
        self.assertNotEqual(self.caches(), [])


class Installer(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tools = Path(scratch.name)
        self.log = self.tools / "calls.log"
        record = f'printf "%s\\n" "$(basename "$0") $*" >> {shlex.quote(str(self.log))}'
        for name in ("apt-get", "groupadd", "useradd", "usermod", "install", "find", "chown", "chmod", "systemctl"):
            self.tool(name, record)
        self.tool("getent", "exit 2")
        self.tool("id", '[ "$1" = -u ] && echo 0 && exit 0\n[ "$1" = walle-voice ] && exit 0\nexit 1')

    def tool(self, name: str, body: str) -> None:
        path = self.tools / name
        path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        path.chmod(0o755)

    def calls(self, members: str) -> list[list[str]]:
        environment = {"PATH": f"{self.tools}:{os.environ['PATH']}"}
        done = subprocess.run(["bash", str(BOX / "install.sh"), members], env=environment, capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return [line.split() for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_kiosk_account_gets_no_group_that_opens_a_device(self) -> None:
        created = [call for call in self.calls("none") if call[0] == "useradd"]
        self.assertEqual(len(created), 1)
        words = set(",".join(created[0]).split(","))
        self.assertEqual(words & {"video", "render", "audio", "input", "gpio", "plugdev"}, set())

    def test_kiosk_account_of_an_earlier_install_loses_its_old_groups(self) -> None:
        self.tool("id", '[ "$1" = -u ] && echo 0 && exit 0\n[ "$1" = walle-screen ] && exit 0\nexit 1')
        calls = self.calls("none")
        self.assertEqual([call for call in calls if call[0] == "useradd"], [])
        self.assertIn(["usermod", "-G", "walle-screen"], calls)

    def test_named_users_join_the_group_that_may_switch(self) -> None:
        joined = [call for call in self.calls("walle-voice") if call[:2] == ["usermod", "-aG"]]
        self.assertEqual([(call[-2], call[-1]) for call in joined], [("walle-screen", "walle-voice")])

    def test_old_bytecode_is_removed_and_the_code_closed_to_other_users(self) -> None:
        calls = self.calls("none")
        swept = [call for call in calls if call[0] == "find" and "__pycache__" in call]
        closed = [call for call in calls if call[0] in ("chown", "chmod") and "/usr/local/lib/walle-screen" in call]
        self.assertEqual((len(swept), len(closed)), (1, 2))
