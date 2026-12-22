import unittest
from pathlib import Path

import yaml

from scripts.home.wizard import lan

RECORDED = Path(__file__).parent / "recorded"
LISTING = (RECORDED / "lan.txt").read_text()
INTEGRATIONS = yaml.safe_load((RECORDED / "integrations.yml").read_text())


class LanTest(unittest.TestCase):
    def test_only_devices_without_a_cloud_a_camera_or_a_lock_are_shown(self):
        found = {one.title: one for one in lan.usable(LISTING, INTEGRATIONS)}
        self.assertEqual(set(found), {"Philips Hue", "Shelly", "Google Cast"})
        self.assertEqual(found["Philips Hue"].name, "Hue Bridge - 0A0B0C")
        self.assertEqual(found["Shelly"].address, "192.0.2.11")

    def test_an_empty_network_gives_an_empty_list(self):
        self.assertEqual(lan.usable("", INTEGRATIONS), [])


if __name__ == "__main__":
    unittest.main()
