import os
import pty
import select
import shutil
import sys
import tempfile
import time
import unittest
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

PASSWORD = "0" * 6 + "1" * 6
NETWORK = "Cozmo_12AB34"
SPEECH_KEY = "speech of the test"
PI = """\
applications:
  svc-virt-incus:
    services:
      incus:
        instances:
          walle-robot:
            type: container
            devices:
              gid: 44
              proxy: []
            nesting: true
"""
INSTANCE = """\
# the box
applications:
  web-app-hermes:
    secrets:
      credentials:
        {key}
tail: end
"""
SSH = """#!/usr/bin/env python3
import socket, sys, time
if "-L" in sys.argv:
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(sys.argv[sys.argv.index("-L") + 1].split(":")[0])
    time.sleep(60)
"""
ANSIBLE = """#!/bin/sh
printf 'walle | CHANGED => {"stdout": "%s"}\\n' "$ADAPTERS"
"""
INCUS = """#!/bin/sh
printf '%s\\n' "$*" >>"$INCUS_SAW/words"
case "$*" in
  "remote list"*) echo "walle,ssh" ;;
  *"tar -C"*) tar -tf - >"$INCUS_SAW/files" ;;
  *install.sh) cat >"$INCUS_SAW/lines" ;;
esac
"""


@unittest.skipUnless(find_spec("ansible"), "ansible is not installed, so there is no vault to try")
class Desk(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copytree(ROOT / "scripts", self.root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("access.yml", "config.env.example"):
            shutil.copy(ROOT / name, self.root / name)
        (self.root / "config.env.example").rename(self.root / "config.env")
        self.host_vars = self.root / "inventory" / "live" / "host_vars"
        self.host_vars.mkdir(parents=True)
        self.vault_password = self.host_vars.parent / ".password"
        self.vault_password.write_text("vault password of the test")
        self.pi = self.host_vars / "walle.yml"
        self.pi.write_text(PI)
        self.instance = self.host_vars / "walle-robot.yml"
        self.instance.write_text(
            INSTANCE.format(key=self.vaulted("litellm_api_key", SPEECH_KEY).replace("\n", "\n    "))
        )
        self.access = self.root / "access.yml"
        self.stubs = self.root / "stubs"
        self.stubs.mkdir()
        for name, text in (("ssh", SSH), ("ansible", ANSIBLE), ("incus", INCUS)):
            (self.stubs / name).write_text(text)
            (self.stubs / name).chmod(0o755)

    def vaulted(self, name: str, text: str) -> str:
        from ansible.parsing.vault import VaultLib, VaultSecret

        secret = VaultSecret(self.vault_password.read_bytes())
        lines = VaultLib([("default", secret)]).encrypt(text, secret).decode().split()
        header, *body = " ".join(lines[:1]), *lines[1:]
        return f"{name}: !vault |\n" + "".join(f"          {line}\n" for line in (header, *body))

    def environment(self, adapters: str) -> dict[str, str]:
        return {
            "HOME": str(self.root),
            "PATH": f"{self.stubs}:{os.environ['PATH']}",
            "XDG_RUNTIME_DIR": str(self.root),
            "ANSIBLE_BIN": str(self.stubs / "ansible"),
            "ANSIBLE_VAULT_BIN": str(Path(sys.executable).parent / "ansible-vault"),
            "PYTHON_BIN": sys.executable,
            "INFINITO_DIR": str(self.root),
            "ADAPTERS": adapters,
            "INCUS_SAW": str(self.root),
        }

    def talk(self, script: str, answers: list[str], adapters: str) -> tuple[int, str]:
        """Args:
            script: a script under scripts/.
            answers: what the owner types, one per question.
            adapters: the lines the Pi answers.

        Returns:
            The exit code and everything the terminal showed.
        """
        child, terminal = pty.fork()
        if child == 0:
            environment = self.environment(adapters)
            os.execvpe("bash", ["bash", str(self.root / "scripts" / script)], environment)
        shown, left, deadline = b"", list(answers), time.monotonic() + 60
        while time.monotonic() < deadline:
            ready, _, _ = select.select([terminal], [], [], 0.1)
            if ready:
                try:
                    shown += os.read(terminal, 4096)
                except OSError:
                    break
            elif left and shown.rstrip(b" ").endswith((b":", b"done.")):
                os.write(terminal, left.pop(0).encode() + b"\n")
                shown += b"\n"
        _, status = os.waitpid(child, 0)
        return os.waitstatus_to_exitcode(status), shown.decode()
