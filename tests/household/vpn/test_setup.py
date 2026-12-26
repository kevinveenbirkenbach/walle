import unittest
from functools import partial

from tests.household.vpn import _samples as samples
from tests.household.vpn import _terminal as terminal
from tests.household.vpn._workspace import BLOCKED, RULES, SERVERS, WorkspaceTest

MISSING, DESTROY = "[yes/no]: ", "[yes/no]: "


class SetupTest(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.file = self.space.root / "my download.conf"
        self.private, self.public, self.preshared = (samples.key() for _ in range(3))
        self.save(samples.airvpn(self.private, self.public, self.preshared))

    def save(self, text):
        self.file.write_text(text, encoding="utf-8")
        self.file.chmod(0o644)

    def setup(self, answers, file):
        return terminal.run(
            ["bash", "scripts/household/vpn/setup.sh", str(file)],
            self.space.environment(),
            self.space.root,
            answers,
            60,
        )

    def credentials(self):
        status, shown = self.setup([(MISSING, "no"), (DESTROY, "yes")], self.file)
        self.assertEqual(status, 0, shown)
        found = self.space.role()["secrets"]["credentials"]
        return [
            found[f"provider_{name}_key"] for name in ("private", "preshared")
        ], shown

    def switch(self, value):
        command = ["bash", "scripts/household/vpn/switch.sh", value]
        return terminal.run(command, self.space.environment(), self.space.root, [], 60)

    def set_up_and_switched_off(self):
        self.setup([(MISSING, "no"), (DESTROY, "no")], self.file)
        self.assertEqual(self.switch("off")[0], 0)
        self.save(self.file.read_text(encoding="utf-8"))

    def unchanged(self, run):
        before = self.space.pi_vars.read_text(), self.space.servers.read_text()
        status, shown = run()
        self.assertNotEqual(status, 0, shown)
        after = self.space.pi_vars.read_text(), self.space.servers.read_text()
        self.assertEqual(after, before)
        self.assertTrue(self.file.exists())
        return shown

    def test_values_land_in_the_inventory_and_no_key_is_seen(self):
        keys, shown = self.credentials()
        self.assertEqual(keys, [self.private, self.preshared])
        provider = self.space.role()["networks"]["provider"]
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
        self.assertEqual(self.credentials()[0], [private, ""])
        provider = self.space.role()["networks"]["provider"]
        self.assertEqual(provider["public_key"], public)
        second = self.space.pi_vars.read_text()
        self.assertNotIn(self.public, second)
        marker = "  svc-net-wireguard:"
        self.assertEqual(first.split(marker)[0], second.split(marker)[0])
        self.assertEqual(first.split("\nusers:")[1], second.split("\nusers:")[1])

    def test_missing_device_stops_before_anything_is_written(self):
        self.unchanged(lambda: self.setup([(MISSING, "yes")], self.file))

    def test_core_that_locks_the_box_in_is_refused(self):
        self.set_up_and_switched_off()
        self.space.rules.write_text(BLOCKED, encoding="utf-8")
        for run in (lambda: self.setup([], self.file), lambda: self.switch("on")):
            self.unchanged(run)
            self.assertIn("do not buy a VPN yet, docs/requirements", run()[1])
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o644)

    def undeployed(self):
        lines = RULES.splitlines(keepends=True)
        walls = [number for number, line in enumerate(lines) if "!=" in line]
        accept = next(line for line in lines if "accept\n" in line)
        without = RULES.replace(accept, "")
        old = '{ "eth0", "wg-provider" }', '"eth0"'
        for wall in walls:
            yield "".join(
                line.replace(*old) if number == wall else line
                for number, line in enumerate(lines)
            )
        yield without.replace(*old)
        yield without
        yield without.replace("\t}\n", accept + "\t}\n")
        yield RULES.replace(accept, accept.replace("instbr0", "agentbr0"))
        yield "".join(line for line in lines if "instbr0" not in line)
        yield ""

    def test_core_that_is_not_on_the_pi_yet_is_refused(self):
        self.set_up_and_switched_off()
        rules = self.space.pi / "rules"
        for text in self.undeployed():
            with self.subTest(text=text):
                rules.write_text(text, encoding="utf-8")
                self.unchanged(lambda: self.setup([], self.file))
                self.unchanged(lambda: self.switch("on"))
                self.assertEqual(self.file.stat().st_mode & 0o777, 0o644)
        rules.unlink()
        self.unchanged(lambda: self.setup([], self.file))
        self.unchanged(lambda: self.switch("on"))
        self.assertEqual(self.switch("off")[0], 0)
        rules.write_text(RULES, encoding="utf-8")
        self.assertEqual(self.switch("on")[0], 0)

    def test_file_with_two_servers_is_refused(self):
        text = self.file.read_text(encoding="utf-8")
        self.save(text + text[text.index("[Peer]") :])
        self.unchanged(lambda: self.setup([], self.file))

    def test_each_unusable_file_is_refused_with_one_sentence(self):
        private = samples.key()
        good = samples.airvpn(private, samples.key(), samples.key())
        for why, text in (
            ("no private key", good.replace(f"PrivateKey = {private}\n", "")),
            ("2 servers", good + "\n" + good[good.index("[Peer]") :]),
            ("0 IPv4 addresses", good.replace("10.139.7.21/32,", "")),
            ("not a WireGuard file", "<html>sign in</html>\n"),
        ):
            with self.subTest(why=why):
                self.save(text)
                shown = self.unchanged(lambda: self.setup([], self.file))
                [said] = [line for line in shown.splitlines() if "FAIL" in line]
                self.assertIn(why, said)
                self.assertNotRegex(said, r"[.!?] ")

    def test_linked_file_is_destroyed_behind_the_link(self):
        link = self.space.root / "link.conf"
        link.symlink_to(self.file)
        self.setup([(MISSING, "no"), (DESTROY, "yes")], link)
        self.assertFalse(self.file.exists())
        self.assertFalse(link.is_symlink())

    def test_what_would_fail_later_is_said_before_the_file_is_asked_for(self):
        self.space.access.write_text("network: {lan_egress: [films]}\n")
        for file in ("", self.file):
            shown = self.unchanged(partial(self.setup, [], file))
            self.assertIn("lan_egress", shown)
            self.assertNotIn("FILE is missing", shown)
            self.assertEqual(self.file.stat().st_mode & 0o777, 0o644)

    def test_no_file_named(self):
        command = ["bash", "scripts/household/vpn/setup.sh"]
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

    def test_switch_on_puts_the_pi_back_into_the_group(self):
        self.setup([(MISSING, "no"), (DESTROY, "no")], self.file)
        listed = self.space.servers.read_text(encoding="utf-8")
        self.assertEqual(self.switch("off")[0], 0)
        self.space.servers.write_text(SERVERS, encoding="utf-8")
        self.assertEqual(self.switch("off")[0], 0)
        self.assertEqual(self.space.group(), {})
        self.assertEqual(self.switch("on")[0], 0)
        self.assertEqual(self.space.servers.read_text(encoding="utf-8"), listed)

    def test_switch_without_a_tunnel_is_refused(self):
        self.unchanged(lambda: self.switch("on"))
        self.unchanged(lambda: self.switch("maybe"))


if __name__ == "__main__":
    unittest.main()
