import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import read_inventory
import write_inventory
from inventory_values import load
from walle_cozmo import settings

from ._desk import NETWORK, PASSWORD, ROOT, SPEECH_KEY, STUBS, Desk

BOX = "scripts/agent/cozmo/box"
ONE = "ADAPTER wlan0 uplink pi\\\\nADAPTER wlx00c0ca123456 usb pi\\\\nADAPTER wlan2 built-in pi"
ANSWERS = ["", "yes", "", "12ab34", PASSWORD, "21:00", "07:00", "Europe/Berlin"]
LONG = "-".join(("01234", "56789", "01234"))
WRONG_LONG = (LONG.replace("-", ""), "0" * 17, "-" * 17, "-".join(("0123", "56789", "01234")), "-".join(("0" * 8, "0" * 8)))


class TestWizard(Desk):
    def everything_written(self) -> str:
        files = [path for path in self.root.rglob("*") if path.is_file() and "scripts" not in path.parts]
        return "".join(path.read_text(errors="replace") for path in files)

    def test_it_writes_every_line_and_shows_the_password_nowhere(self) -> None:
        typed = " ".join(PASSWORD.lower())
        answers = [*ANSWERS[:4], "00000O111111", typed, *ANSWERS[5:]]
        code, shown = self.talk("household/cozmo/wizard.sh", answers, ONE)
        self.assertEqual(code, 0, shown)
        for secret in (PASSWORD, PASSWORD.lower(), typed, "00000O111111"):
            self.assertNotIn(secret, shown)
            self.assertNotIn(secret, self.everything_written())
        self.assertEqual(self.access.read_text(), (ROOT / "access.yml").read_text())
        box = load(self.pi)["applications"]["svc-virt-incus"]["services"]["incus"]["instances"]["walle-robot"]
        self.assertEqual((box["devices"]["wifi"], box["devices"]["gid"], box["nesting"]), ("wlx00c0ca123456", 44, True))
        self.assertEqual(load(self.instance)["tail"], "end")
        self.deploys(PASSWORD)

    def test_the_password_of_a_cozmo_with_a_button_needs_its_lines_and_reaches_the_box(self) -> None:
        answers = [*ANSWERS[:4], *WRONG_LONG, LONG, *ANSWERS[5:]]
        code, shown = self.talk("household/cozmo/wizard.sh", answers, ONE)
        self.assertEqual(code, 0, shown)
        self.assertNotIn(LONG, shown + self.everything_written())
        self.deploys(LONG)

    def deploys(self, password: str) -> None:
        code, shown = self.talk("deploy/cozmo.sh install", [], "")
        self.assertEqual(code, 0, shown)
        chosen, *others = (self.root / "lines").read_text().splitlines()
        self.assertEqual(others, ["wlx00c0ca123456", NETWORK, password, SPEECH_KEY])
        self.assertEqual(settings.parse(json.loads(chosen), "box").timezone.key, "Europe/Berlin")
        self.assertIn("./box/install.sh", (self.root / "files").read_text().splitlines())
        for text in (shown, (self.root / "words").read_text()):
            self.assertNotIn(password, text)
            self.assertNotIn(SPEECH_KEY, text)

    def test_it_writes_nothing_when_something_is_wrong(self) -> None:
        before = [path.read_text() for path in (self.pi, self.instance)]
        for adapters, answers in (
            ("ADAPTER wlan0 uplink pi", ANSWERS),
            (ONE, ["", "no"]),
            (ONE, [*ANSWERS[:5], ""]),
            (ONE, [*ANSWERS[:7], ""]),
        ):
            with self.subTest(answers=answers):
                code, shown = self.talk("household/cozmo/wizard.sh", answers, adapters)
                self.assertEqual(code, 1, shown)
                self.assertEqual([path.read_text() for path in (self.pi, self.instance)], before)

    def test_a_second_run_keeps_the_password_or_replaces_it(self) -> None:
        self.assertEqual(self.talk("household/cozmo/wizard.sh", ANSWERS, ONE)[0], 0)
        once = [path.read_text() for path in (self.pi,)]
        first = read_inventory.read(self.instance)[read_inventory.BLOCK]
        self.assertEqual(self.talk("household/cozmo/wizard.sh", ["", "yes", "keep", "22:00", *ANSWERS[6:]], ONE)[0], 0)
        self.assertEqual([path.read_text() for path in (self.pi,)], once)
        kept = read_inventory.read(self.instance)[read_inventory.BLOCK]
        self.assertEqual(kept["quiet_from"], "22:00")
        self.assertEqual(str(kept["wifi_password"]), str(first["wifi_password"]))
        self.deploys(PASSWORD)
        fresh = ["", "yes", "maybe", "new", "", "AAAAAA", "B" * 12, *ANSWERS[5:]]
        self.assertEqual(self.talk("household/cozmo/wizard.sh", fresh, ONE)[0], 0)
        last = read_inventory.read(self.instance)[read_inventory.BLOCK]
        self.assertEqual((last["network"], last["quiet_from"]), ("Cozmo_AAAAAA", "21:00"))
        self.assertNotEqual(str(last["wifi_password"]), str(first["wifi_password"]))

    def test_it_asks_again_after_a_time_or_a_zone_that_does_not_exist(self) -> None:
        answers = [*ANSWERS[:5], "25:00", "21:00", "21:00", "7", "07:00", "Moon/Crater", "Europe/Berlin"]
        code, shown = self.talk("household/cozmo/wizard.sh", answers, ONE)
        self.assertEqual(code, 0, shown)
        block = load(self.instance)[read_inventory.BLOCK]
        self.assertEqual(
            (block["quiet_from"], block["quiet_to"], block["timezone"]), ("21:00", "07:00", "Europe/Berlin")
        )

    def test_it_takes_everything_out_of_the_box_again(self) -> None:
        self.assertEqual(self.talk("deploy/cozmo.sh remove", [], "")[0], 0)
        self.assertEqual((self.root / "removal").read_bytes(), (ROOT / BOX / "remove.sh").read_bytes())
        self.assertFalse((self.root / "lines").exists())
        for words in ("", " both", " install remove"):
            with self.subTest(words=words):
                self.assertEqual(self.talk(f"deploy/cozmo.sh{words}", [], "")[0], 1)


class TestHelpers(Desk):
    def write(self, vaulted: str, keep: bool = False, **changed: str) -> tuple[int, str]:
        chosen = {"adapter": "wlx00c0ca123456", "network": NETWORK, "quiet-from": "21:00", "quiet-to": "07:00"}
        chosen |= {"timezone": "UTC", "instance-host": "walle-robot"}
        files = {"pi": self.pi, "instance": self.instance}
        argv = [word for name, value in (files | chosen | changed).items() for word in (f"--{name}", str(value))]
        if keep:
            place = argv.index("--network")
            argv[place : place + 2] = ["--keep-network"]
        with (
            unittest.mock.patch("sys.stdin", io.StringIO(vaulted)),
            redirect_stderr(io.StringIO()) as wrong,
            redirect_stdout(io.StringIO()),
        ):
            return write_inventory.main(argv), wrong.getvalue()

    def test_a_wrong_choice_is_named_and_writes_nothing(self) -> None:
        before = [path.read_text() for path in (self.pi, self.instance)]
        good = self.vaulted("wifi_password", PASSWORD)
        cases = [
            ({"network": 'Cozmo_12AB34"\n'}, "network"),
            ({"adapter": "wlx00c0ca123456; reboot"}, "adapter"),
            ({"quiet-to": "21:00"}, "quiet_to"),
            ({"instance-host": "other"}, "other"),
            ({"pi": str(self.root / "gone.yml")}, "gone.yml"),
        ]
        for changed, named in cases:
            with self.subTest(changed=changed):
                code, wrong = self.write(good, **changed)
                self.assertEqual(code, 1)
                self.assertIn(named, wrong)
        self.assertEqual(self.write(f"wifi_password: {PASSWORD}")[0], 1)
        self.assertEqual(self.write("", keep=True)[0], 1)
        self.assertEqual([path.read_text() for path in (self.pi, self.instance)], before)

    def test_a_password_from_the_inventory_has_one_of_the_two_shapes(self) -> None:
        for good in (PASSWORD, LONG):
            self.assertEqual(read_inventory.shaped("wifi_password", good), good)
        for bad in WRONG_LONG:
            with self.subTest(bad), self.assertRaises(read_inventory.InventoryError):
                read_inventory.shaped("wifi_password", bad)

    def test_a_missing_line_is_named_and_a_wrong_secret_is_not_shown(self) -> None:
        self.assertEqual(self.write(self.vaulted("wifi_password", "no password"))[0], 0)
        argv = ["--pi", self.pi, "--instance", self.instance, "--instance-host", "walle-robot"]
        argv = [str(word) for word in (*argv, "--vault-password-file", self.vault_password)]
        for text, named in ((self.instance.read_text(), "wifi_password"), ("a: b", "WALLE_COZMO")):
            self.instance.write_text(text)
            with redirect_stderr(io.StringIO()) as wrong, redirect_stdout(io.StringIO()) as out:
                self.assertEqual(read_inventory.main(argv), 1)
            self.assertIn(named, wrong.getvalue())
            self.assertNotIn("no password", wrong.getvalue())
            self.assertEqual(out.getvalue(), "")


class TestAdapters(unittest.TestCase):
    def test_the_box_cannot_offer_an_adapter_of_the_pi(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copy(STUBS / "box.sh", folder / "incus")
        (folder / "incus").chmod(0o755)
        done = subprocess.run(
            ["bash", ROOT / "scripts/pi/remote/household/wifi-adapters.sh", "walle-robot", "default"],
            env={"PATH": f"{folder}:{os.environ['PATH']}"},
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("ADAPTER wlx00c0ca123456 usb box", done.stdout.splitlines())
        self.assertNotIn(" lo ", done.stdout)


class TestSettings(unittest.TestCase):
    def test_every_missing_unknown_or_wrong_key_is_named(self) -> None:
        good = {**read_inventory.FIXED, "quiet_from": "21:00", "quiet_to": "07:00", "timezone": "UTC"}
        self.assertEqual(settings.parse(good, "test").robot_port, 5551)
        for name in good:
            with self.subTest(name=name):
                for data in ({key: good[key] for key in good if key != name}, good | {name: None}):
                    with self.assertRaisesRegex(settings.SettingsError, name):
                        settings.parse(data, "test")
        with self.assertRaisesRegex(settings.SettingsError, "speed"):
            settings.parse(good | {"speed": 500}, "test")
        with self.assertRaisesRegex(settings.SettingsError, "nowhere.json"):
            settings.load(Path("/nowhere.json"))


if __name__ == "__main__":
    unittest.main()
