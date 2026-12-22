from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .terminal import Stop


class Safe:
    def __init__(self, vault: str, password_file: str) -> None:
        """
        Args:
            vault: the ansible-vault program.
            password_file: the file with the vault password.
        """
        self._vault = vault
        self._password = ["--vault-password-file", password_file]

    def _run(self, action: str, given: str, path: Path) -> str:
        words = [self._vault, action, *self._password, "--output", "-", "-"]
        done = subprocess.run(
            words, input=given, capture_output=True, text=True, check=False
        )
        if done.returncode:
            raise Stop(f"{path}: ansible-vault {action} failed: {done.stderr.strip()}")
        return done.stdout

    def read(self, path: Path) -> str:
        """
        Args:
            path: an encrypted file of the live inventory.

        Returns:
            Its text.

        Raises:
            Stop: the file is missing or the vault password does not fit.
        """
        if not path.exists():
            raise Stop(f"{path} is missing")
        return self._run("decrypt", path.read_text(encoding="utf-8"), path)

    def write(self, path: Path, text: str) -> None:
        """
        Args:
            path: the file of the live inventory.
            text: what to encrypt into it.

        Raises:
            Stop: it could not be encrypted.
        """
        hidden = self._run("encrypt", text, path)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fresh = path.with_suffix(".new")
        fresh.touch(mode=0o600)
        fresh.write_text(hidden, encoding="utf-8")
        os.replace(fresh, path)
