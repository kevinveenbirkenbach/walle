from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[3]
BIN = ROOT / "tests" / "household" / "vpn" / "bin"
UPLINK = "{{ INCUS_INSTANCE_UPLINK | default('lo') }}"
BLOCKED = f'iifname "x" oifname != "{UPLINK}" drop\n'
TEMPLATE = f'iifname "x" oifname != {{ "{UPLINK}", "{{{{ INCUS_INSTANCE_TUNNEL }}}}" }} drop\n'
RULES = """\
table inet infinito_svc_virt_incus {
	chain forward {
		type filter hook forward priority mangle; policy accept;
		iifname "wsbr*" oifname "agentbr0" drop
		iifname "instbr0" oifname != { "eth0", "wg-provider" } drop
		oifname "instbr0" iifname != { "eth0", "wg-provider" } drop
		iifname "instbr0" oifname "wg-provider" accept
		iifname "instbr0" ip daddr { 10.0.0.0/8, 192.168.0.0/16 } drop
		iifname "instbr0" ip6 daddr { fc00::/7, fe80::/10 } drop
	}
}
"""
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
        self.pi = root / "pi"
        self.pi.mkdir()
        (self.pi / "rules").write_text(RULES, encoding="utf-8")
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
        self.rules.write_text(TEMPLATE, encoding="utf-8")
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
            "PATH": f"{BIN}:{os.environ['PATH']}",
            "XDG_RUNTIME_DIR": str(self.root),
            "INFINITO_DIR": str(self.core),
            "PYTHON_BIN": sys.executable,
            "ANSIBLE_BIN": str(BIN / "_ansible.py"),
            "ANSIBLE_VAULT_BIN": str(BIN / "vault.sh"),
            "FAKE_PI": str(self.pi),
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
