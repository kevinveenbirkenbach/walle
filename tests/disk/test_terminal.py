import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class TerminalTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copytree(ROOT / "scripts", self.root / "walle" / "scripts")
        shutil.copy(ROOT / "config.env.example", self.root / "walle" / "config.env")
        self.called = self.root / "ssh was called"
        ssh = self.root / "bin" / "ssh"
        ssh.parent.mkdir()
        ssh.write_text(f"#!/bin/sh\ntouch '{self.called}'\n", encoding="utf-8")
        ssh.chmod(0o755)

    def test_without_a_terminal_the_pi_is_not_even_called(self):
        script = self.root / "walle" / "scripts" / "pi" / "terminal.sh"
        path = f"{self.root / 'bin'}:{os.environ['PATH']}"
        place = {**os.environ, "PATH": path, "XDG_RUNTIME_DIR": str(self.root)}
        for action in (["look"], ["prepare", "BIG"], ["adopt", "BIG"]):
            with self.subTest(action=action):
                done = subprocess.run(
                    ["bash", str(script), "homedisk", *action],
                    env=place,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    check=False,
                )
                self.assertNotEqual(done.returncode, 0)
                self.assertFalse(self.called.exists())

    def test_a_second_signal_does_not_stop_the_closing(self):
        code = (
            "import os, signal\n"
            "from homedisk import __main__ as tool\n"
            "signal.signal(signal.SIGINT, tool.stop)\n"
            "try:\n"
            "    os.kill(os.getpid(), signal.SIGINT)\n"
            "finally:\n"
            "    for number in tool.STOPS:\n"
            "        os.kill(os.getpid(), number)\n"
            "    print('closed')\n"
        )
        done = subprocess.run(
            [sys.executable, "-B", "-c", code],
            cwd=ROOT / "scripts" / "pi",
            capture_output=True,
            check=False,
        )
        self.assertEqual(done.stdout, b"closed\n")

    def test_the_tool_itself_refuses_a_run_without_a_terminal(self):
        done = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "homedisk",
                "box",
                "home-box",
                "prepare",
                "BIG",
            ],
            cwd=ROOT / "scripts" / "pi",
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
        )
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stdout, b"")


if __name__ == "__main__":
    unittest.main()
