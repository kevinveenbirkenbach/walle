import shutil
import unittest

from tests.household.disk.test_templates import CORE_APPS, EXAMPLE, fill
from tests.household.vpn import _samples as samples
from tests.household.vpn import _terminal as terminal
from tests.household.vpn._workspace import ROOT, WorkspaceTest

NOBODY, DEVICE = "  lan_egress: []\n", "{cidr: 192.168.7.20/32, proto: tcp, port: 8096, reason: films}"


@unittest.skipUnless(shutil.which("ansible"), "ansible renders the templates")
class NewValuesTest(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.access(NOBODY.replace("[]", f"[{DEVICE}]"))
        instance = self.space.live / "host_vars" / "walle-robot.yml"
        for template, target in (("pi.yml.j2", self.space.pi_vars), ("instance.yml.j2", instance)):
            names = {"PI_HOST": "walle", "INSTANCE_HOST": "walle-robot", "INSTANCE_APPS": CORE_APPS}
            fill(template, target, EXAMPLE, **names, ACCESS_FILE=str(self.space.access)).check_returncode()

    def access(self, egress):
        whole = (ROOT / "access.yml").read_text(encoding="utf-8")
        self.assertIn(NOBODY, whole)
        self.space.access.write_text(whole.replace(NOBODY, egress, 1), encoding="utf-8")

    def run_in_space(self, answers, *command):
        return terminal.run(list(command), self.space.environment(), self.space.root, answers, 60)

    def check(self):
        return self.run_in_space([], "make", "-s", "-f", str(ROOT / "Makefile"), "check-inventory")

    def test_make_check_inventory_passes_with_the_values_of_the_setup(self):
        before = self.check()
        self.assertEqual(before[0], 0, before[1])
        file = self.space.root / "tunnel.conf"
        file.write_text(samples.proton(samples.key(), samples.key()), encoding="utf-8")
        answers = [("[yes/no]: ", "no"), ("[yes/no]: ", "yes")]
        status, shown = self.run_in_space(answers, "bash", "scripts/household/vpn/setup.sh", str(file))
        self.assertEqual(status, 0, shown)
        self.assertIs(self.space.role()["networks"]["provider"]["enabled"], True)
        self.assertEqual(self.check(), before)
        self.access(NOBODY)
        status, shown = self.check()
        self.assertNotEqual(status, 0, shown)
        self.assertIn("provider.lan_egress", shown)


if __name__ == "__main__":
    unittest.main()
