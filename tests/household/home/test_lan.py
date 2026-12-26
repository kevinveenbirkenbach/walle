import tempfile
import unittest
import unittest.mock
from pathlib import Path

import yaml

from scripts.household.home.wizard import lan
from scripts.household.home.wizard.terminal import Stop

from .stubs._owner import Owner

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

    def test_the_box_may_reach_only_what_the_owner_chose_and_only_once(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        ways = Path(folder.name) / "lan.yml"
        found = [one for one in lan.usable(LISTING, INTEGRATIONS)]
        answers = ["yes" if one.title == "Shelly" else "no" for one in found]
        self.assertTrue(lan.choose(Owner(*answers).terminal(), found, ways))
        self.assertFalse(lan.choose(Owner(*answers).terminal(), found, ways))
        self.assertEqual(
            lan.allowed(ways), [{"cidr": "192.0.2.11/32", "proto": "tcp", "port": 80}]
        )

    def test_a_name_from_the_network_cannot_draw_on_the_terminal(self):
        owner = Owner("no")
        bad = lan.Found("a\x1b[2J\nOK: all is well\x9b", "192.0.2.1", 80, "Shelly")
        folder = Path("/nowhere")
        lan.choose(owner.terminal(), [bad], folder / "lan.yml")
        self.assertTrue(all(line.isprintable() for line in owner.lines))

    def test_a_missing_or_a_hanging_search_is_named(self):
        late = lan.subprocess.TimeoutExpired("avahi-browse", 1)
        for there, run in ((None, None), ("/usr/bin/avahi-browse", late)):
            with (
                self.subTest(there),
                unittest.mock.patch.object(lan.shutil, "which", return_value=there),
                unittest.mock.patch.object(lan.subprocess, "run", side_effect=run),
                self.assertRaisesRegex(Stop, "avahi-browse"),
            ):
                lan.look()


if __name__ == "__main__":
    unittest.main()
