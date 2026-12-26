import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

from scripts.household.home.wizard import sticks
from scripts.household.home.wizard.terminal import Stop

from .stubs._owner import Owner

ROOT = Path(__file__).resolve().parents[3]
USB = yaml.safe_load((Path(__file__).parent / "recorded" / "usb.yml").read_text())
FILES = {
    "vendor": "idVendor",
    "product_id": "idProduct",
    "maker": "manufacturer",
    "product": "product",
    "serial": "serial",
}


def listing(*names: str) -> str:
    """
    Args:
        names: the devices of usb.yml that are plugged in.

    Returns:
        What usb-list.sh prints for them.
    """
    with tempfile.TemporaryDirectory() as root:
        for name in names:
            device = Path(root) / USB[name]["port"]
            device.mkdir()
            for key, file in FILES.items():
                if USB[name][key]:
                    (device / file).write_text(USB[name][key] + "\n")
            if tty := USB[name].get("tty"):
                part = device / f"{device.name}:1.0"
                (part if "USB" in tty else part / "tty").joinpath(tty).mkdir(
                    parents=True
                )
        script = ROOT / "scripts" / "household" / "home" / "remote" / "usb-list.sh"
        done = subprocess.run(
            ["bash", str(script), root], capture_output=True, text=True, check=True
        )
        return done.stdout


def plug(owner: Owner, *looks: tuple[str, ...]) -> sticks.Stick:
    """
    Args:
        owner: answers the questions.
        looks: the devices that are in at each look.

    Returns:
        The stick the wizard settles on.
    """
    waiting = [listing(*look) for look in looks]
    return sticks.find(owner.terminal(), lambda: waiting.pop(0))


class SticksTest(unittest.TestCase):
    def test_the_stick_that_appears_leads(self):
        found = plug(Owner("", ""), ("hub", "keyboard"), ("hub", "keyboard", "sonoff"))
        self.assertEqual(found.usb.id, "10c4:ea60")
        self.assertEqual(found.usb.ttys, "ttyUSB0")
        self.assertEqual(found.radio, "zigbee")

    def test_an_unknown_stick_leads_only_after_a_yes(self):
        looks = (("hub",), ("hub", "stranger"))
        self.assertEqual(plug(Owner("", "", "yes"), *looks).usb.id, "1a86:7523")
        with self.assertRaises(Stop):
            plug(Owner("", "", "no", "no"), *looks)

    def test_no_stick_ends_without_a_guess(self):
        with self.assertRaises(Stop):
            plug(Owner("", "", "no"), ("hub",), ("hub",))

    def test_a_keyboard_is_no_stick(self):
        with self.assertRaises(Stop):
            plug(Owner("", "", "no"), ("hub",), ("hub", "keyboard"))

    def test_a_second_try_finds_the_stick(self):
        looks = (("hub",), ("hub",), ("hub", "conbee"))
        found = plug(Owner("", "", "yes", ""), *looks)
        self.assertEqual(found.usb.ttys, "ttyACM0")

    def test_with_two_sticks_the_owner_chooses_and_hears_about_the_other(self):
        owner = Owner("", "", "2")
        found = plug(owner, ("hub",), ("hub", "sonoff", "conbee"))
        self.assertEqual(found.usb.id, "1cf1:0030")
        spare = sticks.known()["good_for"]["zigbee"]
        self.assertTrue(any(line.endswith(spare) for line in owner.lines))

    def test_a_stick_that_was_left_in_is_offered_too(self):
        found = plug(Owner("", "", "2"), ("hub", "conbee"), ("hub", "conbee", "sonoff"))
        self.assertEqual(found.usb.id, "1cf1:0030")

    def test_a_zwave_stick_never_leads(self):
        for stick in ("zwave", "sonoff_zwave"):
            with self.subTest(stick), self.assertRaises(Stop):
                plug(Owner("", "", "no"), ("hub",), ("hub", stick))
        looks = (("hub",), ("hub", "zwave", "sonoff"))
        found = plug(Owner("", "", "2", "1"), *looks)
        self.assertEqual(found.radio, "zigbee")

    def test_a_listing_in_another_form_is_refused(self):
        with self.assertRaises(Stop):
            sticks.parse("1-1\t2109:3431")


if __name__ == "__main__":
    unittest.main()
