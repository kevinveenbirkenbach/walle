from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

from ruamel.yaml import YAML, YAMLError
from walle_cozmo import settings

BLOCK = "WALLE_COZMO"
PASSWORD = "wifi_password"
OWNER_KEYS = ("quiet_from", "quiet_to", "timezone")
SPEECH_KEY = ("applications", "web-app-hermes", "secrets", "credentials", "litellm_api_key")
INSTANCES = ("applications", "svc-virt-incus", "services", "incus", "instances")
FIXED = {
    "robot_host": "172.31.1.1",
    "robot_port": 5551,
    "state_file": "/run/walle/state.json",
    "mute_file": "/run/walle/mute",
    "speech_url": "http://127.0.0.1:8081/v1/audio/speech",
    "speech_model": "tts-1",
    "speech_voice": "alloy",
    "callers": ["hermes"],
}
SHAPES = {
    "adapter": (re.compile(r"[a-z][a-z0-9]{0,14}"), "the name of a WiFi adapter such as wlx00c0ca123456"),
    "network": (re.compile(r"Cozmo_[0-9A-F]{6}"), "the name on the face of the robot, such as Cozmo_12AB34"),
    PASSWORD: (re.compile(r"[0-9A-F]{12}|(?=.{17}\Z)(?:[0-9]+-){2}[0-9]+"), "12 signs from 0 to 9 and A to F, or 15 digits and two -"),
}


class InventoryError(ValueError):
    pass


def read(path: Path) -> object:
    """Args:
        path: a YAML file of the inventory.

    Returns:
        The document.

    Raises:
        InventoryError: the file is missing or no YAML.
    """
    try:
        return YAML().load(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise InventoryError(f"{path} cannot be read: {error.strerror}") from error
    except YAMLError as error:
        raise InventoryError(f"{path} is no valid YAML") from error


def dig(data: object, path: tuple[str, ...], source: Path) -> object:
    """Args:
        data: the loaded document.
        path: the keys on the way to a value.
        source: the file, for the error text.

    Returns:
        The value.

    Raises:
        InventoryError: a key on the way is missing.
    """
    for key in path:
        if not hasattr(data, "keys") or key not in data:
            raise InventoryError(f"{source} has no {'.'.join(path)}")
        data = data[key]
    return data


def shaped(name: str, value: object) -> str:
    """Args:
        name: what the value is: adapter, network or wifi_password.
        value: the value.

    Returns:
        The value.

    Raises:
        InventoryError: the value has another shape; the text never repeats it.
    """
    pattern, meaning = SHAPES[name]
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise InventoryError(f"{name} must be {meaning}")
    return str(value)


def service_settings(block: object, source: Path) -> dict[str, object]:
    """Args:
        block: what the owner chose, with quiet_from, quiet_to and timezone.
        source: the file, for the error text.

    Returns:
        The settings of the service in the box.

    Raises:
        InventoryError: a choice is missing or wrong.
    """
    chosen = {key: str(dig(block, (key,), source)) for key in OWNER_KEYS}
    values = {**FIXED, **chosen}
    try:
        settings.parse(values, f"{source}: {BLOCK}")
    except settings.SettingsError as error:
        raise InventoryError(str(error)) from error
    return values


def decrypter(password_file: Path) -> Callable[[object], str]:
    """Args:
        password_file: the file with the vault password.

    Returns:
        What turns a vaulted value into its plain text.
    """
    from ansible.constants import DEFAULT_VAULT_ID_MATCH
    from ansible.errors import AnsibleError
    from ansible.parsing.vault import VaultLib, VaultSecret

    vault = VaultLib([(DEFAULT_VAULT_ID_MATCH, VaultSecret(password_file.read_bytes().strip()))])

    def decrypt(vaulted: object) -> str:
        try:
            return vault.decrypt(str(vaulted).encode()).decode()
        except AnsibleError:
            raise InventoryError(f"a secret does not open with {password_file}") from None

    return decrypt


def box_lines(pi: Path, instance: Path, host: str, decrypt: Callable[[object], str]) -> list[str]:
    """Args:
        pi: the host_vars of the Pi.
        instance: the host_vars of the box.
        host: the inventory name of the box.
        decrypt: turns a vaulted value into its plain text.

    Returns:
        The five lines install.sh reads.

    Raises:
        InventoryError: a line cannot be filled; the text names what is missing.
    """
    data = read(instance)
    block = dig(data, (BLOCK,), instance)
    adapter = dig(read(pi), (*INSTANCES, host, "devices", "wifi"), pi)
    key = decrypt(dig(data, SPEECH_KEY, instance))
    if not key or not key.isprintable():
        raise InventoryError(f"{instance}: {'.'.join(SPEECH_KEY)} holds no key")
    return [
        json.dumps(service_settings(block, instance)),
        shaped("adapter", adapter),
        shaped("network", dig(block, ("network",), instance)),
        shaped(PASSWORD, decrypt(dig(block, (PASSWORD,), instance))),
        key,
    ]


def main(argv: list[str]) -> int:
    """Args:
        argv: the files, the name of the box and the vault password file.

    Returns:
        0 once the five lines are on stdout, 1 when something is missing.
    """
    parser = argparse.ArgumentParser(description="read what the box needs to know about the robot")
    for name in ("--pi", "--instance", "--vault-password-file"):
        parser.add_argument(name, required=True, type=Path)
    parser.add_argument("--instance-host", required=True)
    args = parser.parse_args(argv)
    try:
        lines = box_lines(args.pi, args.instance, args.instance_host, decrypter(args.vault_password_file))
    except (InventoryError, OSError) as error:
        sys.stderr.write(f"FAIL: {error}\n")
        return 1
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
