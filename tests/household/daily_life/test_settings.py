import os
from unittest import mock

from ._case import ProgramCase

CLOUD = ("dav_path", "task_list", "shared_calendars", "birthday_calendar", "bin_calendar")
SETTINGS = ("state_dir", "timezone", *CLOUD, "tell", "household", "titles_for_model", "latitude", "longitude", "chat", "calendars")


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
