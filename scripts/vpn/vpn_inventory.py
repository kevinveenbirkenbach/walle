from __future__ import annotations

import argparse
import io
import ipaddress
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError as LayoutError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "setup"))

import inventory_put
from wireguard_file import Profile, Refusal, parse, read_closed

ROLE = ("applications", "svc-net-wireguard")
PROVIDER = (*ROLE, "networks", "provider")
CREDENTIALS = (*ROLE, "secrets", "credentials")
INCUS = ("applications", "svc-virt-incus", "services", "incus")
GROUP = ("all", "children", "svc-net-wireguard", "hosts")
DNS_PORT = 53

KeyPath = tuple[str, ...]


class TaggedLoader(yaml.SafeLoader):
    pass


TaggedLoader.add_multi_constructor(
    "!", lambda _loader, _suffix, node: yaml.serialize(node)
)


def _load(path: Path) -> Any:
    try:
        return yaml.load(path.read_text(encoding="utf-8"), Loader=TaggedLoader) or {}  # noqa: S506
    except FileNotFoundError:
        raise Refusal(f"{path} is missing") from None
    except yaml.YAMLError:
        raise Refusal(f"{path} is no valid YAML") from None


def _dig(node: Any, path: KeyPath) -> Any:
    for part in path:
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _without(node: Any, path: KeyPath) -> Any:
    if not isinstance(node, dict) or not path:
        return node
    rest = {key: value for key, value in node.items() if key != path[0]}
    if len(path) > 1:
        inner = _without(node.get(path[0]), path[1:])
        if inner:
            rest[path[0]] = inner
    return rest


def _nested(path: KeyPath, block: str) -> str:
    lines = [f"{'  ' * depth}{part}:\n" for depth, part in enumerate(path[:-1])]
    pad = "  " * (len(path) - 1)
    return "".join(lines) + "".join(pad + line for line in block.splitlines(True))


def write(target: Path, changes: list[tuple[KeyPath, str]]) -> None:
    """Args:
        target: the inventory file.
        changes: key path and the YAML block, key included, that goes there.

    Raises:
        Refusal: the file could not take the blocks without touching anything else.
    """
    before = target.read_text(encoding="utf-8")
    after, placed = before, True
    old = new = None
    try:
        for path, block in changes:
            after = inventory_put.put(after, _nested(path, block), path)
        old = yaml.load(before, Loader=TaggedLoader)  # noqa: S506
        new = yaml.load(after, Loader=TaggedLoader)  # noqa: S506
        for path, block in changes:
            wanted = yaml.load(block, Loader=TaggedLoader)  # noqa: S506
            placed = placed and {path[-1]: _dig(new, path)} == wanted
    except (LayoutError, yaml.YAMLError):
        placed = False
    for path, _block in changes:
        old, new = _without(old, path), _without(new, path)
    if not placed or old != new:
        raise Refusal(
            f"{target} has a layout the VPN values do not fit into; nothing was written"
        )
    inventory_put.replace_file(target, after)


def lan_egress(access: Path) -> list[dict[str, Any]]:
    """Args:
        access: access.yml.

    Returns:
        network.lan_egress, each entry with the single address it opens.

    Raises:
        Refusal: an entry opens more than one device or the DNS port.
    """
    found = []
    for entry in _dig(_load(access), ("network", "lan_egress")) or []:
        try:
            network = ipaddress.IPv4Network(str(entry["cidr"]))
            complete = {"proto", "port", "reason"} <= set(entry)
        except (KeyError, TypeError, ValueError):
            complete = False
        if not complete:
            raise Refusal(
                f"{access} holds a lan_egress entry that lacks a cidr, proto, port or reason"
            )
        if network.prefixlen != 32:
            raise Refusal(
                f"{access} opens {network} in lan_egress; the tunnel takes single devices, "
                "so write one entry with /32 per device"
            )
        if entry["port"] == DNS_PORT:
            raise Refusal(
                f"{access} opens port {DNS_PORT} in lan_egress; behind the tunnel every "
                "name lookup goes to the VPN provider, so remove that entry"
            )
        found.append({**entry, "address": str(network.network_address)})
    return found


def bridge(pi_vars: Any, core_services: Path, instance: str) -> dict[str, str]:
    """Args:
        pi_vars: the loaded host_vars of the Pi.
        core_services: meta/services.yml of core's svc-virt-incus.
        instance: the Incus instance of the box.

    Returns:
        Name and subnet of the bridge the box hangs on.

    Raises:
        Refusal: the box is unknown or its address lies outside that bridge.
    """
    defaults = _dig(_load(core_services), ("incus", "instance_network")) or {}
    own = _dig(pi_vars, (*INCUS, "instance_network")) or {}
    network = {**defaults, **own}
    address = _dig(pi_vars, (*INCUS, "instances", instance, "ipv4"))
    try:
        subnet = ipaddress.IPv4Interface(str(network["ipv4"])).network
        inside = ipaddress.IPv4Address(str(address)) in subnet
    except (KeyError, ValueError):
        inside = False
    if not inside:
        raise Refusal(
            f"the address of {instance} does not lie in the bridge of the box, "
            "so the tunnel would not cover it"
        )
    return {"name": str(network["name"]), "subnet": str(subnet)}


def provider_block(
    profile: Profile, scope: dict[str, str], egress: list[dict[str, Any]]
) -> str:
    """Args:
        profile: the parsed file.
        scope: name and subnet of the bridge of the box.
        egress: the devices at home the box may still reach.

    Returns:
        networks.provider of svc-net-wireguard as YAML, without any secret.
    """
    values = {
        "enabled": True,
        "address": profile.address,
        "public_key": profile.public_key,
        "endpoint": {"host": profile.host, "port": profile.port},
        "allowed_ips": ["0.0.0.0/0"],
        "dns": profile.dns,
        "scope": {"roles": [], "bridges": [scope]},
        "forwards": [],
        "lan_ports": [],
        "lan_egress": [
            {
                "address": entry["address"],
                "port": entry["port"],
                "protocol": entry["proto"],
            }
            for entry in egress
        ],
        "mesh": [],
    }
    out = io.StringIO()
    YAML().dump({"provider": values}, out)
    return out.getvalue()


def vaulted(name: str, secret: str, vault: list[str]) -> str:
    """Args:
        name: the key in the inventory.
        secret: the value; an empty one stays an empty string.
        vault: the ansible-vault binary and the vault password file.

    Returns:
        The YAML block of the key.

    Raises:
        Refusal: ansible-vault did not encrypt the value.
    """
    if not secret:
        return f'{name}: ""\n'
    binary, password_file = vault
    command = [binary, "encrypt_string", "--vault-password-file", password_file]
    done = subprocess.run(
        [*command, "--stdin-name", name],
        input=secret,
        text=True,
        capture_output=True,
        check=False,
    )
    if done.returncode or not done.stdout.startswith(f"{name}: !vault |"):
        raise Refusal(
            f"ansible-vault could not encrypt {name} with {password_file}; "
            "nothing was written"
        )
    return done.stdout.rstrip("\n") + "\n"


def _profile(path: str) -> Profile:
    text, was_open = read_closed(path)
    if was_open:
        print(f"Other users of this computer could read {path}; now only you can.")
    try:
        return parse(text)
    except Refusal as exc:
        raise Refusal(f"{path} {exc}") from None


def inspect(args: argparse.Namespace) -> list[str]:
    profile = _profile(args.file)
    extra = "with" if profile.preshared_key else "without"
    return [
        f"OK: a WireGuard file for one server, {profile.host}, {extra} a preshared key"
    ]


def devices(args: argparse.Namespace) -> list[str]:
    pi_vars = _load(args.pi)
    listed = _dig(pi_vars, (*INCUS, "instances", args.instance, "lan_egress")) or []
    known = {(e.get("cidr"), e.get("proto"), e.get("port")) for e in listed}
    lines = []
    for entry in lan_egress(args.access):
        rule = (entry["cidr"], entry["proto"], entry["port"])
        note = "" if rule in known else f" (not in {args.pi} yet, so still closed)"
        lines.append(f"  - {rule[0]} {rule[1]} port {rule[2]}: {entry['reason']}{note}")
    return lines or ["  - none: he reaches no device at home"]


def store(args: argparse.Namespace) -> list[str]:
    profile = _profile(args.file)
    scope = bridge(_load(args.pi), args.core_services, args.instance)
    block = provider_block(profile, scope, lan_egress(args.access))
    vault = [args.vault_bin, args.vault_password_file]
    secrets = {
        "provider_private_key": profile.private_key,
        "provider_preshared_key": profile.preshared_key,
    }
    changes = [(PROVIDER, block)] + [
        ((*CREDENTIALS, name), vaulted(name, secret, vault))
        for name, secret in secrets.items()
    ]
    member = _dig(_load(args.inventory), (*GROUP, args.host))
    if member is None:
        write(args.inventory, [((*GROUP, args.host), f"{args.host}: {{}}\n")])
    write(args.pi, changes)
    return [
        f"OK: {args.pi} holds the tunnel to {profile.host} around {scope['name']}, "
        "both keys encrypted, and the VPN is switched on"
    ]


def state(args: argparse.Namespace) -> list[str]:
    provider = _dig(_load(args.pi), PROVIDER) or {}
    bridges = _dig(provider, ("scope", "bridges")) or []
    position = {True: "on", False: "off"}.get(provider.get("enabled"))
    return [f"{position} {bridges[0]['name']}" if position and bridges else "missing"]


def switch(args: argparse.Namespace) -> list[str]:
    key = _dig(_load(args.pi), (*CREDENTIALS, "provider_private_key"))
    if not key or state(args) == ["missing"]:
        raise Refusal(
            "no VPN is set up yet; run make setup-vpn FILE=<path of the downloaded file>"
        )
    write(args.pi, [((*PROVIDER, "enabled"), f"enabled: {args.value}\n")])
    return [f"OK: {'.'.join((*PROVIDER, 'enabled'))} is {args.value} in {args.pi}"]


COMMANDS: dict[str, tuple[Callable[[argparse.Namespace], list[str]], list[str]]] = {
    "inspect": (inspect, ["file"]),
    "devices": (devices, ["access", "pi", "instance"]),
    "store": (
        store,
        ["file", "access", "pi", "instance", "host", "inventory"]
        + ["core_services", "vault_bin", "vault_password_file"],
    ),
    "state": (state, ["pi"]),
    "switch": (switch, ["pi", "value"]),
}
PATHS = {"access", "pi", "inventory", "core_services"}


def main(argv: list[str]) -> int:
    """Args:
        argv: the command and its --options, all of them required.

    Returns:
        0 when the command did its work, 1 when it refused.
    """
    parser = argparse.ArgumentParser(allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, (_run, options) in COMMANDS.items():
        sub = commands.add_parser(name, allow_abbrev=False)
        for option in options:
            kind = Path if option in PATHS else str
            sub.add_argument(f"--{option.replace('_', '-')}", type=kind, required=True)
    args = parser.parse_args(argv)
    try:
        for line in COMMANDS[args.command][0](args):
            print(line)
    except Refusal as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
