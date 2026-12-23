from __future__ import annotations

import hashlib
import http.client
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

QUOTAS = ("applications", "svc-ai-litellm", "services", "litellm", "quotas")
PROBES = {
    "anthropic": ("https://api.anthropic.com/v1/models", lambda key: {"x-api-key": key, "anthropic-version": "2023-06-01"}),
    "openrouter": ("https://openrouter.ai/api/v1/key", lambda key: {"Authorization": f"Bearer {key}"}),
}
TIMEOUT = 40
KEY = re.compile(r"[!-~]+")


class WrongPasswordError(Exception):
    """The vault password does not open a value."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


OPENER = urllib.request.build_opener(_NoRedirect)


def probe(provider: str, key: str) -> int:
    """Args:
        provider: anthropic or openrouter.
        key: the plain key.

    Returns:
        The HTTP status the provider answers, 0 when it cannot be reached or
        drops the answer; a redirect is answered with its own status, so the
        key never follows it.
    """
    url, headers = PROBES[provider]
    request = urllib.request.Request(url, headers=headers(key))
    try:
        with OPENER.open(request, timeout=TIMEOUT) as response:
            return response.status
    except urllib.error.HTTPError as error:
        with error:
            return error.code
    except (OSError, http.client.HTTPException):
        return 0


def _keys(data: object, provider: str) -> list[object]:
    block = data["API"][provider] or {}
    first = [block["api_key"]] if block.get("api_key") else []
    return first + list(block.get("api_keys") or [])


def _labels(data: object, provider: str) -> list[str]:
    node = data
    for part in QUOTAS:
        if not hasattr(node, "get") or part not in node:
            return []
        node = node[part]
    return [str(entry.get("label", "")) for entry in node.get(provider) or []]


def _entries(data: object) -> list[tuple[str, int, str, object]]:
    entries = []
    for provider in PROBES:
        if provider not in (data.get("API") or {}):
            continue
        labels = _labels(data, provider)
        for index, vaulted in enumerate(_keys(data, provider)):
            label = labels[index] if index < len(labels) else "?"
            entries.append((provider, index, label, vaulted))
    return entries


def _defect(key: str | None) -> str | None:
    if key is None:
        return "is not vault-encrypted, still a placeholder or plain text"
    return None if KEY.fullmatch(key) else "is empty or holds a space, a line break or a special letter, store it again"


def verify(
    data: object,
    decrypt: Callable[[object], str | None],
    check: Callable[[str, str], int],
) -> tuple[list[str], bool]:
    """Args:
        data: the loaded host_vars document.
        decrypt: turns a vaulted value into its plain key, None for a value that is not vaulted.
        check: answers the provider's HTTP status for a provider and a key.

    Returns:
        The report lines, which never carry a key, and whether every key works and none repeats.
    """
    lines, seen, good = [], {}, True
    for provider, index, label, vaulted in _entries(data):
        key = decrypt(vaulted)
        name = f"{provider}[{index}] '{label}'"
        if defect := _defect(key):
            good = False
            lines.append(f"FAIL: {name} {defect}")
            continue
        twin = seen.setdefault(hashlib.sha256(key.encode()).hexdigest(), name)
        repeated = twin != name
        status = check(provider, key)
        passed = status == 200 and not repeated
        good = good and passed
        note = f"same key as {twin}" if repeated else "distinct"
        lines.append(f"{'OK' if passed else 'FAIL'}: {name} answers {status}, {note}")
    return lines, good


def _decrypter(password_file: Path) -> Callable[[object], str | None]:
    from ansible.constants import DEFAULT_VAULT_ID_MATCH
    from ansible.errors import AnsibleError
    from ansible.parsing.vault import VaultLib, VaultSecret, is_encrypted

    vault = VaultLib([(DEFAULT_VAULT_ID_MATCH, VaultSecret(password_file.read_bytes().strip()))])

    def decrypt(vaulted: object) -> str | None:
        if not is_encrypted(str(vaulted)):
            return None
        try:
            return vault.decrypt(str(vaulted).encode()).decode()
        except AnsibleError:
            raise WrongPasswordError from None

    return decrypt


def main(argv: list[str]) -> int:
    """Args:
        argv: the host_vars file and the vault password file.

    Returns:
        0 when every key works at its provider and none repeats, 1 otherwise.
        A file that is no YAML is named without its text, which may hold a key.
    """
    try:
        data = YAML().load(Path(argv[0]).read_text(encoding="utf-8"))
    except YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        place = f" near line {mark.line + 1}" if mark else ""
        sys.stdout.write(f"FAIL: {argv[0]} is no valid YAML{place}\n")
        return 1
    try:
        lines, good = verify(data, _decrypter(Path(argv[1])), probe) if isinstance(data, dict) else ([], False)
    except WrongPasswordError:
        lines, good = [f"FAIL: {argv[0]} holds a key that the password in {argv[1]} does not open"], False
    except (AttributeError, TypeError):
        lines, good = [f"FAIL: {argv[0]} holds keys in another layout than make setup-llm-keys writes"], False
    if not lines:
        lines, good = [f"FAIL: {argv[0]} holds no key"], False
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
