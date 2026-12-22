import contextlib
import io
import sys
import tempfile
import unittest
import unittest.mock as mock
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
            f'exec "{ROOT}/tests/vpn/bin/vault.sh" "$@"\n'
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

    def refused(self, *commands, **options):
        files = (self.space.pi_vars, self.space.servers)
        before = [path.read_bytes() for path in files]
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(self.call(command, **options)[0], 1)
                self.assertEqual([path.read_bytes() for path in files], before)

    def access(self, old, new):
        self.assertIn(old, DEVICE)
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
        for layout in (
            "  svc-net-wireguard: {networks: {hub: x}, secrets: {}}\n",
            "  svc-net-wireguard: {networks: {hub: x}}\n",
            "  svc-net-wireguard: &role\n    networks: {}\n  copy:\n    <<: *role\n",
        ):
            self.pi_vars("applications:\n", "applications:\n" + layout)
            self.refused("store", "ready")

    def test_damaged_values_are_refused(self):
        for old, new in (
            ("- {cidr: 192.168.7.20/32", "- films  # {cidr: 192.168.7.20/32"),
            ("proto: tcp", "proto: TCP"),
            ("port: 8096", 'port: "53"'),
            ("port: 8096", "port: 99999"),
            ("port: 8096", "port: true"),
            ("lan_egress:", "lan_egress: 5  #"),
        ):
            with self.subTest(new=new):
                self.space.access.write_text(DEVICE.replace(old, new).split("5  #")[0])
                if "5  #" in new:
                    self.access(old + "\n    - ", old + " 5\n# ")
                self.refused("store", "ready", "devices")
        self.space.access.write_text(DEVICE)
        for old, new in (
            (
                "        instances:\n",
                "        instance_network: foo\n        instances:\n",
            ),
            ("# the Pi", "day: 2024-13-45"),
            ("# the Pi", "same: 1\nsame: 2"),
        ):
            with self.subTest(new=new):
                self.pi_vars(old, new)
                self.refused("store", "ready")
        self.space.pi_vars.write_bytes(PI_VARS.encode() + b"note: \xff\n")
        self.refused("store", "ready", "devices", "state")

    def test_tunnel_without_a_bridge_or_values_is_no_tunnel(self):
        self.call("store")
        whole = self.space.pi_vars.read_text()
        self.space.pi_vars.write_text(
            whole.replace("- name: instbr0\n", "- other: x\n")
        )
        self.refused("state")
        self.pi_vars(
            "applications:\n",
            "applications:\n  svc-net-wireguard: {networks: {provider: foo}}\n",
        )
        self.assertEqual(self.call("state"), (0, "missing\n"))

    def test_folder_that_cannot_be_written_is_a_clear_refusal(self):
        with mock.patch.object(
            vpn_inventory.inventory_put.tempfile,
            "mkstemp",
            side_effect=OSError(28, "No space left on device"),
        ):
            self.refused("store")

    def test_full_disk_between_the_two_files_keeps_the_tunnel_out(self):
        before = self.space.pi_vars.read_bytes()
        real = vpn_inventory.inventory_put.replace_file

        def full(target, text):
            if target == self.space.pi_vars:
                raise OSError(28, "No space left on device")
            real(target, text)

        with mock.patch.object(vpn_inventory.inventory_put, "replace_file", full):
            self.assertEqual(self.call("store")[0], 1)
        self.assertEqual(self.space.pi_vars.read_bytes(), before)
        self.assertEqual(self.call("store")[0], 0)

    def test_a_linked_inventory_stays_a_link(self):
        real = self.space.root / "elsewhere.yml"
        self.space.pi_vars.rename(real)
        self.space.pi_vars.symlink_to(real)
        self.assertEqual(self.call("store")[0], 0)
        self.assertTrue(self.space.pi_vars.is_symlink())
        self.assertIn("svc-net-wireguard", real.read_text())

    def test_line_ends_and_comments_stay(self):
        mixed = PI_VARS.replace("\n", "\r\n", 12).encode()
        self.space.pi_vars.write_bytes(mixed)
        self.assertEqual(self.call("store")[0], 0)
        text = self.space.pi_vars.read_bytes()
        kept = text.splitlines(keepends=True)
        self.assertEqual([x for x in mixed.splitlines(True) if x not in kept], [])
        noted = text.replace(b"enabled: true", b"enabled: true  # mine\r\n   # deeper")
        self.space.pi_vars.write_bytes(noted)
        self.assertEqual(self.call("switch", value="false")[0], 0)
        wanted = noted.replace(b"enabled: true", b"enabled: false")
        self.assertEqual(self.space.pi_vars.read_bytes(), wanted)

    def test_wide_or_name_server_egress_is_refused(self):
        self.access("192.168.7.20/32", "192.168.7.0/24")
        self.refused("store", "ready")
        self.access("8096", "53")
        self.refused("store", "ready")
        self.access(", reason: films", "")
        self.refused("store", "ready")

    def test_device_core_would_refuse_is_refused(self):
        for address in ("192.0.2.20", "192.168.244.20", "10.100.0.5"):
            with self.subTest(address=address):
                self.access("192.168.7.20", address)
                self.refused("store", "ready", "devices")

    def test_damaged_device_list_of_the_pi_is_refused_before_buying(self):
        self.pi_vars("lan_egress: []", "lan_egress: films")
        self.refused("ready")

    def test_device_with_a_list_as_address_is_only_not_known(self):
        self.pi_vars("lan_egress: []", "lan_egress: [{cidr: [a], proto: tcp, port: 1}]")
        self.assertEqual(self.call("devices")[0], 0)

    def test_box_outside_the_bridge_is_refused(self):
        self.pi_vars("192.168.244.10", "192.168.7.10")
        self.refused("store", "ready")
        self.refused("store", "ready", instance="other")

    def test_bridge_without_a_name_is_refused(self):
        services = self.space.core / "roles/svc-virt-incus/meta/services.yml"
        services.write_text("incus: {instance_network: {ipv4: 192.168.244.1/24}}\n")
        self.refused("store", "ready")

    def test_own_bridge_wins_over_the_one_of_core(self):
        self.pi_vars(
            "        instances:\n",
            "        instance_network: {name: br7, ipv4: 192.168.9.1/24}\n"
            "        instances:\n",
        )
        self.refused("store", "ready")
        text = self.space.pi_vars.read_text().replace("192.168.244.10", "192.168.9.10")
        self.space.pi_vars.write_text(text, encoding="utf-8")
        self.assertEqual(self.call("store")[0], 0)
        scope = self.space.role()["networks"]["provider"]["scope"]
        self.assertEqual(
            scope,
            {"roles": [], "bridges": [{"name": "br7", "subnet": "192.168.9.0/24"}]},
        )

    def test_failed_encryption_writes_nothing(self):
        for binary in ("/bin/false", self.space.root / "gone"):
            self.refused("store", vault_password_file="", vault_bin=binary)

    def test_missing_inventory_files_are_refused(self):
        self.refused("store", "ready", access=self.space.root / "none.yml")
        self.refused("store", "ready", inventory=self.space.root / "none.yml")

    def test_device_the_box_firewall_lacks_is_marked(self):
        before = self.call("devices")[1]
        self.pi_vars(
            "lan_egress: []",
            "lan_egress: [{cidr: 192.168.7.20/32, proto: tcp, port: 8096}]",
        )
        self.assertNotEqual(self.call("devices")[1], before)

    def test_ready_writes_nothing(self):
        before = self.space.pi_vars.read_bytes(), self.space.servers.read_bytes()
        self.assertEqual(self.call("ready"), (0, ""))
        after = self.space.pi_vars.read_bytes(), self.space.servers.read_bytes()
        self.assertEqual(after, before)

    def test_state_follows_the_switch(self):
        where = ["instbr0", "192.168.244.10"]
        self.assertEqual(self.call("state")[1].strip(), "missing")
        self.call("store")
        self.assertEqual(self.call("state")[1].split(), ["on", *where])
        self.call("switch", value="false")
        self.assertEqual(self.call("state")[1].split(), ["off", *where])
        self.refused("state", instance="other")


if __name__ == "__main__":
    unittest.main()
