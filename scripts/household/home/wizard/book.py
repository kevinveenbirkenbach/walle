from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import secrets
import subprocess
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

from ..walle_home import policy as rulebook
from .terminal import Stop

FRESH = {
    "version": 1,
    "stages": {"lamps": False, "sockets": False},
    "chat": None,
    "quiet": None,
    "devices": {},
}


def _yaml() -> YAML:
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 4096
    return yaml


def _quoted(value: Any) -> Any:
    if isinstance(value, dict):
        return {name: _quoted(inner) for name, inner in value.items()}
    if isinstance(value, list):
        return [_quoted(inner) for inner in value]
    return DoubleQuotedScalarString(value) if isinstance(value, str) else value


def write(path: Path, text: str) -> None:
    """
    Args:
        path: a file of the live inventory; only its owner may read it.
        text: its new content.
    """
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fresh = path.with_suffix(".new")
    fresh.unlink(missing_ok=True)
    fresh.touch(mode=0o600)
    fresh.write_text(text, encoding="utf-8")
    os.replace(fresh, path)


class Book:
    def __init__(self, path: Path) -> None:
        """
        Args:
            path: the policy file in the live inventory.
        """
        self.path = path
        self._data: Any = None

    @property
    def exists(self) -> bool:
        return self.path.exists()

    @property
    def text(self) -> str:
        return self.path.read_text(encoding="utf-8")

    def begin(self, quiet: dict[str, str]) -> None:
        """
        Args:
            quiet: from and to of the quiet hours.
        """
        self._data = copy.deepcopy(FRESH) | {"quiet": _quoted(quiet)}
        self._save()

    def talk(self, chat: dict[str, Any]) -> None:
        """
        Args:
            chat: homeserver, room, agent and residents.
        """
        self._data["chat"] = _quoted(chat)
        self._save()

    def open(self) -> rulebook.Policy:
        """
        Returns:
            The policy.

        Raises:
            PolicyError: the file is missing or wrong; the message names it.
        """
        policy = rulebook.load(self.path)
        self._data = _yaml().load(self.text)
        return policy

    def put(self, key: str, line: dict[str, Any], gone: list[str]) -> None:
        """
        Args:
            key: the key of a device.
            line: its name, room, rule and what is plugged in.
            gone: keys under which the same device stood before.

        Raises:
            PolicyError: the policy would be wrong with it; nothing is written.
        """
        before = copy.deepcopy(self._data)
        for old in gone:
            self._data["devices"].pop(old, None)
        self._data["devices"][key] = _quoted(line)
        try:
            self._save()
        except rulebook.PolicyError:
            self._data = before
            raise

    def stage(self, name: str) -> None:
        self._data["stages"][name] = True
        self._save()

    def _save(self) -> None:
        out = io.StringIO()
        _yaml().dump(self._data, out)
        rulebook.parse(out.getvalue())
        write(self.path, out.getvalue())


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
        write(path, self._run("encrypt", text, path))


class Secrets:
    def __init__(self, safe: Safe, path: Path) -> None:
        """
        Args:
            safe: encrypts the file.
            path: the file with walle's token and the home's Matrix token.
        """
        self._safe = safe
        self._path = path

    def _read(self) -> dict[str, str | None]:
        return json.loads(self._safe.read(self._path))

    def token(self) -> str:
        """
        Returns:
            walle's token; the first call makes it.
        """
        if not self._path.exists():
            fresh = {"walle": secrets.token_urlsafe(32), "matrix": None}
            self._safe.write(self._path, json.dumps(fresh))
        return self._read()["walle"]

    @property
    def chat_token(self) -> str | None:
        return self._read()["matrix"] if self._path.exists() else None

    def matrix(self, token: str | None) -> None:
        self.token()
        self._safe.write(self._path, json.dumps(self._read() | {"matrix": token}))

    def for_home(self) -> str:
        """
        Returns:
            What Home Assistant gets: only the hash of walle's token.
        """
        mark = hashlib.sha256(self.token().encode()).hexdigest()
        return json.dumps({"walle": mark, "matrix": self._read()["matrix"]})
