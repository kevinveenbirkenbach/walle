import tempfile
import unittest
from functools import partial
from pathlib import Path

from tests.vpn import samples, terminal
from tests.vpn.workspace import BLOCKED, Workspace

MISSING, DESTROY = "[yes/no]: ", "[yes/no]: "


class SetupTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.space = Workspace(Path(folder.name))
        self.file = self.space.root / "my download.conf"
        self.private, self.public, self.preshared = (samples.key() for _ in range(3))
        self.save(samples.airvpn(self.private, self.public, self.preshared))

    def save(self, text):
        self.file.write_text(text, encoding="utf-8")
        self.file.chmod(0o644)

    def setup(self, answers, file):
        return terminal.run(
            ["bash", "scripts/vpn/setup.sh", str(file)],
            self.space.environment(),
            self.space.root,
            answers,
            60,
        )

    def switch(self, value):
        command = ["bash", "scripts/vpn/switch.sh", value]
        return terminal.run(command, self.space.environment(), self.space.root, [], 60)

    def unchanged(self, run):
        before = self.space.pi_vars.read_text(), self.space.servers.read_text()
        status, shown = run()
        self.assertNotEqual(status, 0, shown)
        after = self.space.pi_vars.read_text(), self.space.servers.read_text()
        self.assertEqual(after, before)
        self.assertTrue(self.file.exists())

    def test_values_land_in_the_inventory_and_no_key_is_seen(self):
        status, shown = self.setup([(MISSING, "no"), (DESTROY, "yes")], self.file)
        self.assertEqual(status, 0, shown)
        role = self.space.role()
        self.assertEqual(
            role["secrets"]["credentials"],
            {
                "provider_private_key": self.private,
                "provider_preshared_key": self.preshared,
            },
        )
        provider = role["networks"]["provider"]
        self.assertIs(provider["enabled"], True)
        self.assertEqual(provider["forwards"], [])
        self.assertEqual(
            provider["scope"]["bridges"],
            [{"name": "instbr0", "subnet": "192.168.244.0/24"}],
        )
        self.assertEqual(
            provider["lan_egress"],
            [{"address": "192.168.7.20", "port": 8096, "protocol": "tcp"}],
        )
        self.assertIn("walle", self.space.group())
        self.assertFalse(self.file.exists())
        self.assertIn("make deploy-pi", shown)
        for secret in (self.private, self.preshared):
            self.assertNotIn(secret, shown)
            self.assertNotIn(secret, self.space.vault_log.read_text())
            for path in self.space.root.rglob("*"):
                if path.is_file():
                    self.assertNotIn(secret.encode(), path.read_bytes(), path)

    def test_second_file_replaces_the_first_and_nothing_else(self):
        self.setup([(MISSING, "no"), (DESTROY, "no")], self.file)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        first = self.space.pi_vars.read_text()
        private, public = samples.key(), samples.key()
        self.save(samples.mullvad(private, public))
        status, shown = self.setup([(MISSING, "no"), (DESTROY, "yes")], self.file)
        self.assertEqual(status, 0, shown)
        role = self.space.role()
        self.assertEqual(
            role["secrets"]["credentials"]["provider_private_key"], private
        )
        self.assertEqual(role["secrets"]["credentials"]["provider_preshared_key"], "")
        self.assertEqual(role["networks"]["provider"]["public_key"], public)
        second = self.space.pi_vars.read_text()
        self.assertNotIn(self.public, second)
        marker = "  svc-net-wireguard:"
        self.assertEqual(first.split(marker)[0], second.split(marker)[0])
        self.assertEqual(first.split("\nusers:")[1], second.split("\nusers:")[1])

    def test_missing_device_stops_before_anything_is_written(self):
        self.unchanged(lambda: self.setup([(MISSING, "yes")], self.file))

    def test_core_that_locks_the_box_in_is_refused(self):
        self.space.rules.write_text(BLOCKED, encoding="utf-8")
        self.unchanged(lambda: self.setup([], self.file))
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o644)

    def test_file_with_two_servers_is_refused(self):
        text = self.file.read_text(encoding="utf-8")
        self.save(text + text[text.index("[Peer]") :])
        self.unchanged(lambda: self.setup([], self.file))

    def test_linked_file_is_destroyed_behind_the_link(self):
        link = self.space.root / "link.conf"
        link.symlink_to(self.file)
        self.setup([(MISSING, "no"), (DESTROY, "yes")], link)
        self.assertFalse(self.file.exists())
        self.assertFalse(link.is_symlink())

    def test_what_would_fail_later_is_said_before_the_file_is_asked_for(self):
        self.space.access.write_text("network: {lan_egress: [films]}\n")
        for file in ("", self.file):
            self.unchanged(partial(self.setup, [], file))
            self.assertEqual(self.file.stat().st_mode & 0o777, 0o644)

    def test_no_file_named(self):
        command = ["bash", "scripts/vpn/setup.sh"]
        self.unchanged(
            lambda: terminal.run(
                command, self.space.environment(), self.space.root, [], 60
            )
        )

    def test_switch_changes_one_line(self):
        self.setup([(MISSING, "no"), (DESTROY, "no")], self.file)
        on = self.space.pi_vars.read_text().splitlines()
        self.assertEqual(self.switch("off")[0], 0)
        off = self.space.pi_vars.read_text().splitlines()
        self.assertEqual(len([1 for a, b in zip(on, off, strict=True) if a != b]), 1)
        self.assertIs(self.space.role()["networks"]["provider"]["enabled"], False)
        status, shown = self.switch("on")
        self.assertEqual(status, 0, shown)
        self.assertIn("make deploy-pi", shown)
        self.assertEqual(self.space.pi_vars.read_text().splitlines(), on)

    def test_switch_without_a_tunnel_is_refused(self):
        self.unchanged(lambda: self.switch("on"))
        self.unchanged(lambda: self.switch("maybe"))


if __name__ == "__main__":
    unittest.main()
