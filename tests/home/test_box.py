import tempfile
import unittest
from pathlib import Path

import yaml

from scripts.home.wizard import box
from scripts.home.wizard.terminal import Stop

ROOT = Path(__file__).resolve().parents[2]
PI = """\
# the Pi
ansible_become_password: !vault |
  $ANSIBLE_VAULT;1.1;AES256
  6162
applications:
  svc-virt-incus:
    services:
      incus:
        instances:
          walle:
            type: container
            limits:
              memory: "{memory}"
            ipv4: "192.168.244.10"
users: {{}}
"""
MEMINFO = "MemTotal:        8245248 kB\nMemFree:         100 kB\n"


class BoxTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "pi.yml"
        access = yaml.safe_load((ROOT / "access.yml").read_text())
        self.block = box.build(access["home"], "10c4:ea60", "192.168.244.20", [])

    def put(self, memory: str, reserve: int = 768) -> dict:
        self.path.write_text(PI.format(memory=memory))
        box.put(self.path, "home", self.block, MEMINFO, reserve)
        text = self.path.read_text().replace("!vault", "")
        node = yaml.safe_load(text)["applications"]["svc-virt-incus"]
        return node["services"]["incus"]["instances"]

    def test_the_box_gets_only_the_stick_and_its_own_doors(self):
        home = self.put("5GiB")["home"]
        self.assertEqual(home["devices"]["hotplug"], ["10c4:ea60"])
        self.assertEqual(set(home["devices"]), {"hotplug", "proxy"})
        self.assertEqual(home["lan_egress"], [])
        self.assertNotIn("reason", str(home))

    def test_the_rest_of_the_file_stays(self):
        self.put("5GiB")
        text = self.path.read_text()
        self.assertTrue(text.startswith("# the Pi\n"))
        self.assertIn("  6162\n", text)
        self.assertIn('ipv4: "192.168.244.10"', text)

    def test_a_second_run_changes_nothing(self):
        self.put("5GiB")
        before = self.path.read_text()
        box.put(self.path, "home", self.block, MEMINFO, 768)
        self.assertEqual(self.path.read_text(), before)

    def test_two_boxes_that_want_more_than_the_pi_has_are_refused(self):
        with self.assertRaisesRegex(Stop, "walle"):
            self.put("6GiB")
        self.assertNotIn("home:", self.path.read_text())

    def test_a_missing_file_is_named(self):
        with self.assertRaisesRegex(Stop, "pi.yml"):
            box.put(self.path, "home", self.block, MEMINFO, 768)


if __name__ == "__main__":
    unittest.main()
