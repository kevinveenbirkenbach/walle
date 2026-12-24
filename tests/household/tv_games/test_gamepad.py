from __future__ import annotations

import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import yaml

from scripts.household.gamepad import cli
from scripts.household.gamepad.finder import LookError, appeared, parse

ROOT = Path(__file__).resolve().parents[3]
DEVICES = Path(__file__).parent / "devices"
BOX = "box"
ACCESS = """box:
  type: container
devices:
  usb:
    - id: 1d6b:b206
      reason: camera
  hotplug: []

network:
  lan_egress: []
"""
HOST_VARS = """ansible_host: "{{ PI }}"
secret: !vault |
  $ANSIBLE_VAULT;1.1;AES256
  6162
applications:
  svc-virt-incus:
    services:
      incus:
        instances:
          box:
            devices:
              gid: 44
              usb: ["1d6b:b206"]
            autostart: true
"""


def recorded(name):
    return parse((DEVICES / f"{name}.tsv").read_text(encoding="utf-8"))

CONTROLLER = ("045e:028e", "Controller")


def run(*words):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        status = cli.main([str(word) for word in words])
    return status, out.getvalue(), err.getvalue()


class FindTest(unittest.TestCase):
    def test_each_recorded_gamepad_is_found_with_its_id(self):
        for name, usb_id in (("xbox-360", "045e:028e"), ("dualshock-4", "054c:09cc"), ("snes-style", "0079:0011")):
            with self.subTest(name=name):
                new = appeared(recorded("quiet"), recorded(name))
                self.assertEqual([(device.usb_id, device.has_buttons) for device in new], [(usb_id, True)])

    def test_keyboard_mouse_and_camera_are_no_gamepads(self):
        self.assertFalse(any(device.has_buttons for device in recorded("quiet")))

    def test_a_usb_stick_is_reported_but_not_taken(self):
        status, out, _ = run("find", DEVICES / "quiet.tsv", DEVICES / "stick.tsv")
        self.assertEqual(status, cli.NO_GAMEPAD)
        self.assertIn("0781:5583", out)

    def test_nothing_new_is_no_success(self):
        status, out, _ = run("find", DEVICES / "quiet.tsv", DEVICES / "quiet.tsv")
        self.assertEqual((status, out), (cli.NOTHING_NEW, ""))

    def test_a_dongle_that_was_plugged_in_counts_once_its_gamepad_is_on(self):
        asleep = [device for device in parse("device\t1-1\t2dc8:3106\t8BitDo Receiver\nend\n")]
        awake = parse("device\t1-1\t2dc8:3106\t8BitDo Receiver\nkeys\t1-1\t7cdb000000000000 0 0 0 0\nend\n")
        self.assertEqual([device.usb_id for device in appeared(asleep, awake)], ["2dc8:3106"])

    def test_the_gamepad_comes_alone_when_a_stick_was_plugged_in_too(self):
        both = (DEVICES / "stick.tsv").read_text(encoding="utf-8").replace("end\n", "") + "device\t4-1\t045e:028e\tPad\nkeys\t4-1\t7cdb000000000000 0 0 0 0\nend\n"
        with tempfile.NamedTemporaryFile("w", suffix=".tsv") as now:
            now.write(both)
            now.flush()
            status, out, _ = run("find", DEVICES / "quiet.tsv", now.name)
        self.assertEqual((status, out), (cli.FOUND, "045e:028e\tPad\n"))

    def test_a_name_from_the_device_cannot_break_the_inventory(self):
        device = parse('device\t1-1\t045e:028e\tbad: "name" # \x1b[31m{{ lookup }}\nend\n')[0]
        self.assertRegex(device.name, r"\A[A-Za-z0-9 ._()+-]{1,60}\Z")

    def test_a_name_with_an_odd_line_break_stays_one_name(self):
        for odd in ("\v", "\x1c", "\u2028"):
            with self.subTest(odd=odd):
                self.assertEqual(parse(f"device\t1-1\t045e:028e\tGame{odd}pad\nend\n")[0].name, "Game pad")

    def test_a_list_that_is_cut_off_is_an_error(self):
        for text in ("", "device\t1-1\t045e:028e\tPad\n", "what\nend\n", "Welcome to walle\ndevice\t1-1\t045e:028e\tPad\nend\n", "keys\t1-1\t1\nend\n"):
            with self.subTest(text=text), self.assertRaises(LookError):
                parse(text)

    def test_the_listing_script_prints_what_the_finder_reads(self):
        done = subprocess.run(["bash", str(ROOT / "scripts/household/gamepad/look.sh")], capture_output=True, text=True, check=True)
        self.assertIsInstance(parse(done.stdout), list)


class EnterTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.access = Path(folder.name) / "access.yml"
        self.access.write_text(ACCESS, encoding="utf-8")
        self.host_vars = Path(folder.name) / "pi.yml"
        self.host_vars.write_text(HOST_VARS, encoding="utf-8")
        self.host_vars.chmod(0o600)

    def enter(self, usb_id, name):
        return run("enter", self.access, self.host_vars, BOX, usb_id, name)

    def ids(self):
        listed = [entry["id"] for entry in yaml.safe_load(self.access.read_text(encoding="utf-8"))["devices"]["hotplug"]]
        text = self.host_vars.read_text(encoding="utf-8").replace("!vault ", "")
        passed = yaml.safe_load(text)["applications"]["svc-virt-incus"]["services"]["incus"]["instances"][BOX]["devices"]["hotplug"]
        return listed, passed

    def test_both_files_get_the_gamepad_and_keep_every_other_line(self):
        before = ACCESS.splitlines(), HOST_VARS.splitlines()
        self.assertEqual(self.enter(*CONTROLLER)[0], 0)
        self.assertEqual(self.ids(), (["045e:028e"], ["045e:028e"]))
        after = self.access.read_text(encoding="utf-8").splitlines(), self.host_vars.read_text(encoding="utf-8").splitlines()
        self.assertEqual([line for line in before[0] if line not in after[0] and "hotplug" not in line], [])
        self.assertEqual([line for line in before[1] if line not in after[1]], [])
        self.assertEqual(self.host_vars.stat().st_mode & 0o777, 0o600)

    def test_a_second_gamepad_joins_the_first(self):
        self.enter(*CONTROLLER)
        self.enter("0079:0011", "USB Gamepad")
        self.assertEqual(self.ids(), (["045e:028e", "0079:0011"], ["045e:028e", "0079:0011"]))

    def test_the_same_gamepad_twice_changes_nothing(self):
        self.enter(*CONTROLLER)
        before = self.access.read_bytes(), self.host_vars.read_bytes()
        self.assertEqual(self.enter(*CONTROLLER)[0], 0)
        self.assertEqual((self.access.read_bytes(), self.host_vars.read_bytes()), before)

    def test_a_list_without_entries_takes_the_first_one(self):
        self.access.write_text(ACCESS.replace("hotplug: []", "hotplug:"), encoding="utf-8")
        self.assertEqual(self.enter(*CONTROLLER)[0], 0)
        self.assertEqual(self.ids(), (["045e:028e"], ["045e:028e"]))

    def test_a_list_in_an_unknown_layout_leaves_both_files_alone(self):
        plain = 'devices:\n              gid: 44\n              usb: ["1d6b:b206"]\n'
        self.host_vars.write_text(HOST_VARS.replace(plain, 'devices: {gid: 44, hotplug: ["0079:0011"]}\n'), encoding="utf-8")
        before = self.access.read_bytes(), self.host_vars.read_bytes()
        status, _, err = self.enter(*CONTROLLER)
        self.assertEqual(status, cli.FAILED)
        self.assertIn(str(self.host_vars), err)
        self.assertEqual((self.access.read_bytes(), self.host_vars.read_bytes()), before)

    def test_a_missing_box_leaves_both_files_alone(self):
        before = self.access.read_bytes()
        status, _, err = run("enter", self.access, self.host_vars, "other", "045e:028e", "Pad")
        self.assertEqual(status, cli.FAILED)
        self.assertIn("other", err)
        self.assertEqual(self.access.read_bytes(), before)

    def test_a_missing_file_is_named(self):
        self.host_vars.unlink()
        status, _, err = self.enter(*CONTROLLER)
        self.assertEqual(status, cli.FAILED)
        self.assertIn(str(self.host_vars), err)

    def test_an_id_that_is_none_is_refused(self):
        before = self.access.read_bytes()
        self.assertEqual(self.enter("045E:028E;x", "Controller")[0], cli.FAILED)
        self.assertEqual(self.access.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
