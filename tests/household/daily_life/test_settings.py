import fnmatch
import json
import os
import pathlib
import tomllib
from unittest import mock

import yaml
from walle_guest import keeper, settings

from . import HOME
from ._case import ProgramCase
from .test_guest import HOLD
from .test_keeper import KeeperCase, rights

CLOUD = ("dav_path", "task_list", "shared_calendars", "birthday_calendar", "bin_calendar")
SETTINGS = ("state_dir", "timezone", *CLOUD, "tell", "household", "titles_for_model", "latitude", "longitude", "chat", "calendars")
ACCESS = HOME.parents[2] / "access.yml"
HARMLESS = ("/dev/cec*", "/dev/gpiochip*", "/dev/snd/controlC*", "/dev/snd/pcmC*D*p", "/dev/snd/timer")


def recorders():
    """
    Returns:
        Path of every device file the box gets, apart from the kinds known to take neither picture nor sound; so a new kind counts until somebody looked at it.
    """
    granted = yaml.safe_load(ACCESS.read_text(encoding="utf-8"))["devices"]
    plain = [device["path"] for device in granted["unix_char"]]
    raw = [f"/dev/bus/usb/001/{number:03}" for number, _device in enumerate(granted["usb"], 2)]
    return [path for path in [*plain, *raw] if not any(fnmatch.fnmatchcase(path, kind) for kind in HARMLESS)]


class TestSettings(ProgramCase):
    def rewrite(self, old, new):
        text = self.cloud.config.read_text(encoding="utf-8")
        self.assertIn(old, text)
        self.cloud.config.write_text(text.replace(old, new), encoding="utf-8")

    def test_a_missing_setting_is_named(self):
        whole = self.cloud.config.read_text(encoding="utf-8")
        for name in SETTINGS:
            with self.subTest(name=name):
                kept = [line for line in whole.splitlines() if not line.startswith(f"{name} =")]
                self.cloud.config.write_text("\n".join(kept), encoding="utf-8")
                self.assertIn(name, self.fails("list", "show"))

    def test_a_placeholder_is_named(self):
        self.rewrite("latitude = 52.5163", 'latitude = "<set: number>"')
        self.assertIn("weather.latitude", self.fails("list", "show"))

    def test_a_second_config_is_refused(self):
        other = self.cloud.config.with_name("other.toml")
        other.write_text(self.cloud.config.read_text(encoding="utf-8").replace('["household"]', '["garden"]'), encoding="utf-8")
        for words in (("--config", str(other), "today"), (f"--config={other}", "today"), ("--conf", str(other), "today")):
            with self.subTest(words=words):
                self.fails(*words)
        self.assertEqual([], self.cloud.paths)

    def test_a_missing_file_or_variable_is_named(self):
        for name in ("WALLE_CLOUD_URL", "WALLE_CLOUD_USER", "WALLE_CLOUD_APP_PASSWORD"):
            with self.subTest(name=name), mock.patch.dict(os.environ, {name: ""}):
                self.assertIn(name, self.fails("list", "show"))
        self.cloud.config.unlink()
        self.assertIn(str(self.cloud.config), self.fails("list", "show"))

    def test_a_vote_needs_no_cloud(self):
        with mock.patch.dict(os.environ, {"WALLE_CLOUD_URL": ""}):
            self.works("vote", "start", "food", "Soup", "Pizza")

    def test_the_password_never_leaves_without_encryption(self):
        with mock.patch.dict(os.environ, {"WALLE_CLOUD_URL": "http://cloud.example.org"}):
            self.assertIn("WALLE_CLOUD_URL", self.fails("list", "show"))

    def test_a_calendar_is_shared_or_private_not_both(self):
        self.rewrite('calendars = ["nick-own"]', 'calendars = ["household"]')
        self.fails("today")

    def test_a_missing_argument_ends_with_one_and_names_it(self):
        self.assertIn("entry", self.fails("list", "add"))
        self.assertIn("choice", self.fails("vote", "start", "film"))
        self.fails()
        self.fails("list", "dance")


class TestTemplate(KeeperCase):
    def setUp(self):
        super().setUp()
        patterns = tomllib.loads((HOME / "walle-privacy-switch" / "guest.example.toml").read_text(encoding="utf-8"))["devices"]
        lines = self.config.read_text(encoding="utf-8").splitlines()
        moved = json.dumps([f"{self.root}{pattern}" for pattern in patterns])
        self.config.write_text("\n".join(f"devices = {moved}" if line.startswith("devices") else line for line in lines), encoding="utf-8")
        self.nodes = [pathlib.Path(f"{self.root}{path}") for path in recorders()]
        for node in self.nodes:
            node.parent.mkdir(parents=True, exist_ok=True)
            node.write_text("sound", encoding="utf-8")
            node.chmod(0o660)

    def test_everything_in_the_box_that_records_closes_and_opens_again(self):
        self.works("on")
        self.assertEqual([0] * len(self.nodes), list(map(rights, self.nodes)))
        for node in self.nodes:
            with self.subTest(node=node):
                node.chmod(0o660)
                self.assertIn(str(node), self.fails("status"))
                node.chmod(0)
        self.off()
        self.assertEqual([0o660] * len(self.nodes), list(map(rights, self.nodes)))

    def test_what_a_camera_brings_when_it_is_plugged_in_later_is_closed(self):
        self.keeper = keeper.Keeper(settings.load(self.config), None)
        self.works("on")
        late = [self.root / "dev" / name for name in ("video9", "media3", "snd/pcmC7D0c", "bus/usb/003/009")]
        for node in late:
            node.parent.mkdir(parents=True, exist_ok=True)
            node.write_text("picture", encoding="utf-8")
            node.chmod(0o660)
        self.assertTrue(self.tick())
        self.assertEqual([0] * len(late), list(map(rights, late)))
        self.off()
        self.assertEqual([0o660] * len(late), list(map(rights, late)))

    def test_who_holds_any_of_them_is_named(self):
        for node in self.nodes:
            with self.subTest(node=node):
                self.camera = node
                process = self.hold(HOLD)
                self.assertIn(str(process.pid), self.works("status"))
                process.communicate()
