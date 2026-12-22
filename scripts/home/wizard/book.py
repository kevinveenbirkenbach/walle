from __future__ import annotations

import copy
import io
import os
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

from ..walle_home import policy as rulebook

FRESH = {
    "version": 1,
    "stages": {"lamps": False, "sockets": False},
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


class Book:
    def __init__(self, path: Path) -> None:
        """
        Args:
            path: the policy file in the live inventory.
        """
        self._path = path
        self._data: Any = None

    @property
    def exists(self) -> bool:
        return self._path.exists()

    @property
    def text(self) -> str:
        return self._path.read_text(encoding="utf-8")

    def begin(self, chat: dict[str, Any] | None, quiet: dict[str, str]) -> None:
        """
        Args:
            chat: homeserver, room, agent and residents, or None without a chat.
            quiet: from and to of the quiet hours.
        """
        self._data = {**copy.deepcopy(FRESH), "chat": _quoted(chat), "quiet": _quoted(quiet), "devices": {}}
        self._save()

    def open(self) -> rulebook.Policy:
        """
        Returns:
            The policy.

        Raises:
            PolicyError: the file is missing or wrong; the message names it.
        """
        policy = rulebook.load(self._path)
        self._data = _yaml().load(self.text)
        return policy

    def put(self, key: str, line: dict[str, Any]) -> None:
        """
        Args:
            key: the key of a device.
            line: its name, room, rule and what is plugged in.

        Raises:
            PolicyError: the policy would be wrong with it; nothing is written.
        """
        before = self._data["devices"].get(key)
        self._data["devices"][key] = _quoted(line)
        try:
            self._save()
        except rulebook.PolicyError:
            if before is None:
                del self._data["devices"][key]
            else:
                self._data["devices"][key] = before
            raise

    def stage(self, name: str) -> None:
        self._data["stages"][name] = True
        self._save()

    def _save(self) -> None:
        out = io.StringIO()
        _yaml().dump(self._data, out)
        rulebook.parse(out.getvalue())
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fresh = self._path.with_suffix(".new")
        fresh.touch(mode=0o600)
        fresh.write_text(out.getvalue(), encoding="utf-8")
        os.replace(fresh, self._path)
