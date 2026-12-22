import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import read_inventory
import write_inventory
from inventory_values import load
from walle_cozmo import settings

from .desk import NETWORK, PASSWORD, SPEECH_KEY, Desk

ONE = "ADAPTER wlan0 uplink pi\\\\nADAPTER wlan1 usb pi\\\\nADAPTER wlan2 built-in pi"
ANSWERS = ["", "yes", "", "12ab34", PASSWORD, "21:00", "07:00", "Europe/Berlin"]


class TestWizard(Desk):
    def everything_written(self) -> str:
        files = [path for path in self.root.rglob("*") if path.is_file() and "scripts" not in path.parts]
        return "".join(path.read_text(errors="replace") for path in files)

    def test_it_writes_every_line_and_shows_the_password_nowhere(self) -> None:
        typed = " ".join(PASSWORD.lower())
        answers = [*ANSWERS[:4], "O123456789AB", typed, *ANSWERS[5:]]
        code, shown = self.talk("setup/cozmo/wizard.sh", answers, ONE)
        self.assertEqual(code, 0, shown)
        for secret in (PASSWORD, PASSWORD.lower(), typed, "O123456789AB"):
            self.assertNotIn(secret, shown)
            self.assertNotIn(secret, self.everything_written())
        self.assertEqual(load(self.access)["devices"]["wifi"]["value"], "wlan1")
        self.assertIn("walle-cozmo", load(self.access)["secrets"])
        self.assertEqual(len(load(self.access)["devices"]["unix_char"]), 11)
        box = load(self.pi)["applications"]["svc-virt-incus"]["services"]["incus"]["instances"]["walle-robot"]
        self.assertEqual((box["devices"]["wifi"], box["devices"]["gid"], box["nesting"]), ("wlan1", 44, True))
        self.assertEqual(load(self.instance)["tail"], "end")
        self.deploys()

    def deploys(self) -> None:
        code, shown = self.talk("deploy/cozmo.sh", [], "")
        self.assertEqual(code, 0, shown)
        chosen, *others = (self.root / "lines").read_text().splitlines()
        self.assertEqual(others, ["wlan1", NETWORK, PASSWORD, SPEECH_KEY])
        self.assertEqual(settings.parse(json.loads(chosen), "box").timezone.key, "Europe/Berlin")
        self.assertIn("./box/install.sh", (self.root / "files").read_text().splitlines())
        for text in (shown, (self.root / "words").read_text()):
            self.assertNotIn(PASSWORD, text)
            self.assertNotIn(SPEECH_KEY, text)

    def test_it_writes_nothing_when_something_is_wrong(self) -> None:
        before = [path.read_text() for path in (self.access, self.pi, self.instance)]
        for adapters, answers in (
            ("ADAPTER wlan0 uplink pi", ANSWERS),
            (ONE, ["", "no"]),
            (ONE, [*ANSWERS[:5], "25:00", *ANSWERS[6:]]),
            (ONE, [*ANSWERS[:7], "Moon/Crater"]),
        ):
            with self.subTest(answers=answers):
                code, shown = self.talk("setup/cozmo/wizard.sh", answers, adapters)
                self.assertEqual(code, 1, shown)
                self.assertEqual([path.read_text() for path in (self.access, self.pi, self.instance)], before)

    def test_a_second_run_replaces_the_first(self) -> None:
        self.assertEqual(self.talk("setup/cozmo/wizard.sh", ANSWERS, ONE)[0], 0)
        once = [path.read_text() for path in (self.access, self.pi)]
        self.assertEqual(self.talk("setup/cozmo/wizard.sh", [*ANSWERS[:5], "22:00", *ANSWERS[6:]], ONE)[0], 0)
        self.assertEqual([path.read_text() for path in (self.access, self.pi)], once)
        self.assertEqual(load(self.instance)[read_inventory.BLOCK]["quiet_from"], "22:00")


class TestHelpers(Desk):
    def write(self, vaulted: str, **changed: str) -> tuple[int, str]:
        chosen = {"adapter": "wlan1", "network": NETWORK, "quiet-from": "21:00", "quiet-to": "07:00"}
        chosen |= {"timezone": "UTC", "instance-host": "walle-robot"}
        files = {"access": self.access, "pi": self.pi, "instance": self.instance}
        argv = [word for name, value in (files | chosen | changed).items() for word in (f"--{name}", str(value))]
        with (
            mock.patch("sys.stdin", io.StringIO(vaulted)),
            redirect_stderr(io.StringIO()) as wrong,
            redirect_stdout(io.StringIO()),
        ):
            return write_inventory.main(argv), wrong.getvalue()

    def test_a_wrong_choice_is_named_and_writes_nothing(self) -> None:
        before = [path.read_text() for path in (self.access, self.pi, self.instance)]
        good = self.vaulted("wifi_password", PASSWORD)
        cases = [
            ({"network": 'Cozmo_12AB34"\n'}, "network"),
            ({"adapter": "wlan1; reboot"}, "adapter"),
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
        self.assertEqual([path.read_text() for path in (self.access, self.pi, self.instance)], before)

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
