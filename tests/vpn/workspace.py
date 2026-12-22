from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
BLOCKED = 'iifname "x" oifname != "{{ INCUS_INSTANCE_UPLINK }}" drop\n'
PI_VARS = """\
# the Pi
ansible_host: "192.0.2.10"
ansible_become_password: !vault |
          $ANSIBLE_VAULT;1.1;AES256
          6b657074
applications:
  svc-virt-incus:
    services:
      incus:
        instances:
          walle-robot:
            ipv4: "192.168.244.10"  # fixed
            lan_egress: []
  other-app:
    services: {}
users:
  administrator:
    authorized_keys: []
"""
SERVERS = """\
all:
  children:
    svc-virt-incus:
      hosts:
        walle: {}
"""
DEVICE = """\
network:
  lan_egress:
    - {cidr: 192.168.7.20/32, proto: tcp, port: 8096, reason: films}
"""


class HexLoader(yaml.SafeLoader):
    pass


HexLoader.add_constructor(
    "!vault",
    lambda _loader, node: bytes.fromhex(node.value.split("\n")[1]).decode(),
)


class Workspace:
    def __init__(self, root: Path):
        self.root = root
        self.live = root / "inventory" / "live"
        self.core = root / "core"
        self.pi_vars = self.live / "host_vars" / "walle.yml"
        self.servers = self.live / "servers.yml"
        self.access = root / "access.yml"
        self.vault_log = root / "vault.log"
        shutil.copytree(
            ROOT / "scripts",
            root / "scripts",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        shutil.copy(ROOT / "inventory/config.env.example", root / "config.env")
        self.pi_vars.parent.mkdir(parents=True)
        self.pi_vars.write_text(PI_VARS, encoding="utf-8")
        self.servers.write_text(SERVERS, encoding="utf-8")
        self.access.write_text(DEVICE, encoding="utf-8")
        (self.live / ".password").write_text("vault", encoding="utf-8")
        self.vault_log.write_text("", encoding="utf-8")
        self._core()

    def _core(self) -> None:
        tunnel = self.core / "roles" / "svc-net-wireguard" / "templates"
        incus = self.core / "roles" / "svc-virt-incus"
        tunnel.mkdir(parents=True)
        (incus / "templates").mkdir(parents=True)
        (incus / "meta").mkdir()
        (tunnel / "provider.conf.j2").write_text("", encoding="utf-8")
        self.rules = incus / "templates" / "nftables.conf.j2"
        self.rules.write_text("", encoding="utf-8")
        (incus / "meta" / "services.yml").write_text(
            "incus:\n  instance_network:\n    name: instbr0\n"
            "    ipv4: 192.168.244.1/24\n",
            encoding="utf-8",
        )

    def environment(self) -> dict[str, str]:
        """
        Returns:
            What the scripts need around them, nothing else.
        """
        return {
            "HOME": str(self.root),
            "PATH": os.environ["PATH"],
            "XDG_RUNTIME_DIR": str(self.root),
            "INFINITO_DIR": str(self.core),
            "PYTHON_BIN": sys.executable,
            "ANSIBLE_VAULT_BIN": str(ROOT / "tests" / "vpn" / "bin" / "vault.sh"),
            "FAKE_VAULT_LOG": str(self.vault_log),
        }

    def role(self) -> dict[str, Any]:
        """
        Returns:
            The values of svc-net-wireguard in the inventory, decrypted.
        """
        data = HexLoader(self.pi_vars.read_text(encoding="utf-8")).get_single_data()
        return data["applications"]["svc-net-wireguard"]

    def group(self) -> dict[str, Any]:
        """
        Returns:
            The hosts in the group of svc-net-wireguard.
        """
        data = yaml.safe_load(self.servers.read_text(encoding="utf-8"))
        return data["all"]["children"].get("svc-net-wireguard", {}).get("hosts", {})


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.space = Workspace(Path(folder.name))
