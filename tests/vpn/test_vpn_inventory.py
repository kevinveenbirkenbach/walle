import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "vpn"))

import vpn_inventory

from tests.vpn import samples
from tests.vpn.workspace import DEVICE, PI_VARS, ROOT, Workspace


class InventoryTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.space = Workspace(Path(folder.name))
        self.file = self.space.root / "tunnel.conf"
        self.file.write_text(samples.proton(samples.key(), samples.key()))
        self.file.chmod(0o600)

    def call(self, command, **options):
        vault = self.space.root / "vault.sh"
        vault.write_text(
            f"#!/bin/sh\nFAKE_VAULT_LOG='{self.space.vault_log}' "
            f'exec "{ROOT}/tests/vpn/bin/fake_vault.sh" "$@"\n'
        )
        vault.chmod(0o755)
        values = {
            "file": self.file,
            "access": self.space.access,
            "pi": self.space.pi_vars,
            "instance": "walle-robot",
            "host": "walle",
            "inventory": self.space.servers,
            "core_services": self.space.core / "roles/svc-virt-incus/meta/services.yml",
            "vault_bin": vault,
            "vault_password_file": self.space.live / ".password",
            **options,
        }
        wanted = vpn_inventory.COMMANDS[command][1]
        argv = [f"--{name.replace('_', '-')}={values[name]}" for name in wanted]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = vpn_inventory.main([command, *argv])
        return status, out.getvalue() + err.getvalue()

    def refused(self, command="store", **options):
        before = self.space.pi_vars.read_text()
        self.assertEqual(self.call(command, **options)[0], 1)
        self.assertEqual(self.space.pi_vars.read_text(), before)

    def access(self, old, new):
        self.space.access.write_text(DEVICE.replace(old, new), encoding="utf-8")

    def pi_vars(self, old, new):
        self.assertIn(old, PI_VARS)
        self.space.pi_vars.write_text(PI_VARS.replace(old, new), encoding="utf-8")

    def test_empty_mappings_take_the_values(self):
        for layout in (
            "  svc-net-wireguard: {}\n",
            "  svc-net-wireguard:\n",
            "  svc-net-wireguard:\n    networks: {}  # none\n    secrets: {}\n",
            "  svc-net-wireguard:\n    networks:\n      meshes: [home]\n",
        ):
            with self.subTest(layout=layout):
                self.pi_vars("applications:\n", "applications:\n" + layout)
                self.assertEqual(self.call("store")[0], 0)
                role = self.space.role()
                self.assertTrue(role["networks"]["provider"]["enabled"])
                self.assertTrue(role["secrets"]["credentials"]["provider_private_key"])
                if "meshes" in layout:
                    self.assertEqual(role["networks"]["meshes"], ["home"])

    def test_layout_on_one_line_is_refused_and_kept(self):
        self.pi_vars(
            "applications:\n",
            "applications:\n  svc-net-wireguard: {networks: {hub: x}, secrets: {}}\n",
        )
        self.refused()

    def test_wide_or_name_server_egress_is_refused(self):
        self.access("192.0.2.20/32", "192.0.2.0/24")
        self.refused()
        self.access("8096", "53")
        self.refused()
        self.access(", reason: films", "")
        self.refused()

    def test_box_outside_the_bridge_is_refused(self):
        self.pi_vars("192.168.244.10", "192.168.7.10")
        self.refused()
        self.refused(instance="other")

    def test_own_bridge_wins_over_the_one_of_core(self):
        self.pi_vars(
            "        instances:\n",
            "        instance_network: {name: br7, ipv4: 192.168.7.1/24}\n"
            "        instances:\n",
        )
        self.refused()
        text = self.space.pi_vars.read_text().replace("192.168.244.10", "192.168.7.10")
        self.space.pi_vars.write_text(text, encoding="utf-8")
        self.assertEqual(self.call("store")[0], 0)
        scope = self.space.role()["networks"]["provider"]["scope"]
        self.assertEqual(
            scope,
            {"roles": [], "bridges": [{"name": "br7", "subnet": "192.168.7.0/24"}]},
        )

    def test_failed_encryption_writes_nothing(self):
        self.refused(vault_password_file="", vault_bin="/bin/false")

    def test_missing_inventory_files_are_refused(self):
        self.refused(access=self.space.root / "none.yml")
        self.refused(inventory=self.space.root / "none.yml")

    def test_device_the_box_firewall_lacks_is_marked(self):
        before = self.call("devices")[1]
        self.pi_vars(
            "lan_egress: []",
            "lan_egress: [{cidr: 192.0.2.20/32, proto: tcp, port: 8096}]",
        )
        self.assertNotEqual(self.call("devices")[1], before)

    def test_state_follows_the_switch(self):
        self.assertEqual(self.call("state")[1].strip(), "missing")
        self.call("store")
        self.assertEqual(self.call("state")[1].split(), ["on", "instbr0"])
        self.call("switch", value="false")
        self.assertEqual(self.call("state")[1].split(), ["off", "instbr0"])


if __name__ == "__main__":
    unittest.main()
