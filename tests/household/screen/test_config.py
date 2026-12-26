from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.household.screen import config
from tests.household.screen import _bench as bench


class Settings(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.values = bench.pairs(self.folder)

    def load(self, changes: dict[str, str]) -> config.Config:
        return config.load(bench.write(self.folder, {**self.values, **changes}))

    def test_complete_file_loads_with_typed_values(self) -> None:
        loaded = self.load({"SCREEN_HOSTS": "login.example, *.cdn.example", "SCREEN_BROWSER_FLAGS": "--no-sandbox,--test-type", "SCREEN_IDLE_SECONDS": "90"})
        self.assertEqual(loaded.hosts, ("login.example", "*.cdn.example"))
        self.assertEqual(loaded.browser_flags, ("--no-sandbox", "--test-type"))
        self.assertEqual(loaded.idle_seconds, 90)
        self.assertEqual(loaded.run_dir, self.folder / "run")
        self.assertEqual(loaded.run_units, ("menu.service",))

    def test_example_file_of_the_box_loads(self) -> None:
        loaded = config.load(bench.REPO / config.EXAMPLE)
        self.assertGreater(loaded.idle_seconds, 0)
        self.assertGreater(loaded.port, 1023)

    def test_every_missing_key_ends_with_an_error_that_names_it(self) -> None:
        for key in self.values:
            with self.subTest(key=key):
                rest = {name: value for name, value in self.values.items() if name != key}
                with self.assertRaises(config.ConfigError) as caught:
                    config.load(bench.write(self.folder, rest))
                self.assertIn(key, str(caught.exception))

    def test_keys_that_may_stay_empty(self) -> None:
        empty = {key for key in self.values if self._loads({key: ""})}
        self.assertEqual(empty, {"SCREEN_HOSTS", "SCREEN_BROWSER_FLAGS", "SCREEN_RUN_UNITS"})

    def _loads(self, changes: dict[str, str]) -> bool:
        try:
            self.load(changes)
        except config.ConfigError:
            return False
        return True

    def test_missing_file_ends_with_an_error_that_names_it(self) -> None:
        missing = self.folder / "nowhere.env"
        with self.assertRaises(config.ConfigError) as caught:
            config.load(missing)
        self.assertIn(str(missing), str(caught.exception))

    def test_number_that_is_no_number_is_refused(self) -> None:
        for value in ("ten", "-5", "1.5", "10s"):
            with self.subTest(value=value):
                self.assertFalse(self._loads({"SCREEN_IDLE_SECONDS": value}))

    def test_number_outside_what_can_work_is_refused(self) -> None:
        odd = (
            ("SCREEN_PORT", "0"),
            ("SCREEN_PORT", "80"),
            ("SCREEN_PORT", "99999"),
            ("SCREEN_REACH_SECONDS", "0"),
            ("SCREEN_REACH_SECONDS", "3600"),
            ("SCREEN_PHOTO_SECONDS", "0"),
            ("SCREEN_CARD_SECONDS", "0"),
            ("SCREEN_IDLE_SECONDS", "\u00b2"),
            ("SCREEN_IDLE_SECONDS", "\u0663"),
            ("SCREEN_ALARM_SECONDS", "9" * 5000),
        )
        for key, value in odd:
            with self.subTest(key=key, value=value[:12]):
                self.assertFalse(self._loads({key: value}))

    def test_unit_names_must_look_like_unit_names(self) -> None:
        for key, value in (("SCREEN_RUN_UNITS", "menu.service,two words"), ("SCREEN_RUN_UNITS", "-H"), ("SCREEN_KIOSK_UNIT", "a.service,b.service"), ("SCREEN_KIOSK_UNIT", "kiosk;reboot")):
            with self.subTest(key=key, value=value):
                self.assertFalse(self._loads({key: value}))
        self.assertTrue(self._loads({"SCREEN_RUN_UNITS": "menu.service, my\\x2dmenu.service, getty@tty1.service"}))

    def test_address_must_be_a_web_address_with_a_plain_host(self) -> None:
        for value in ("jellyfin.example", "file:///etc/passwd", "javascript:alert(1)", "http://", "http://a b/", "http://exa_mple , EXCLUDE */", "ftp://films.example/"):
            with self.subTest(value=value):
                self.assertFalse(self._loads({"SCREEN_FILMS_URL": value}))
                self.assertFalse(self._loads({"SCREEN_GAMES_URL": value}))

    def test_address_that_carries_a_secret_is_refused_and_never_repeated(self) -> None:
        secret = "s3cr3t-t0ken"
        addresses = (
            f"https://films.example/web/?api_key={secret}",
            f"https://walle:{secret}@films.example/",
            f"https://{secret}@films.example/",
            f"https://films.example/web/#{secret}",
            f"https://films.example:port{secret}/",
            f"https://films.example/;api_key={secret}",
            f"https://films.example/%3Fapi_key={secret}",
        )
        for key in ("SCREEN_FILMS_URL", "SCREEN_GAMES_URL"):
            for address in addresses:
                with self.subTest(key=key, address=address):
                    with self.assertRaises(config.ConfigError) as caught:
                        self.load({key: address})
                    self.assertIn(key, str(caught.exception))
                    self.assertNotIn(secret, str(caught.exception))

    def test_host_list_that_holds_an_address_is_refused_and_never_repeated(self) -> None:
        with self.assertRaises(config.ConfigError) as caught:
            self.load({"SCREEN_HOSTS": "login.example, https://walle:s3cr3t-t0ken@films.example"})
        self.assertIn("SCREEN_HOSTS", str(caught.exception))
        self.assertNotIn("s3cr3t-t0ken", str(caught.exception))

    def test_good_addresses_are_kept_as_written(self) -> None:
        for value in ("http://films.example:8096/web/", "https://Films.Example/", "http://192.0.2.7/", "http://[fd00::7]:8096/"):
            with self.subTest(value=value):
                self.assertEqual(self.load({"SCREEN_FILMS_URL": value}).films_url, value)

    def test_host_list_takes_names_and_leading_wildcards_only(self) -> None:
        for value in ("*", "a b", "login.example MAP * 192.0.2.1", "http://login.example", "login.example:443", "*.*.example", "-x.example"):
            with self.subTest(value=value):
                self.assertFalse(self._loads({"SCREEN_HOSTS": value}))

    def test_comment_lines_and_quotes_are_understood(self) -> None:
        text = bench.write(self.folder, self.values).read_text(encoding="utf-8")
        text = "# Param: SCREEN_PORT - a comment with SCREEN_PORT=1\n" + text.replace("SCREEN_KIOSK_UNIT=kiosk.service", 'SCREEN_KIOSK_UNIT="quoted.service"')
        path = self.folder / "quoted.env"
        path.write_text(text, encoding="utf-8")
        loaded = config.load(path)
        self.assertEqual(loaded.kiosk_unit, "quoted.service")
        self.assertEqual(str(loaded.port), self.values["SCREEN_PORT"])

    def test_environment_must_name_the_file(self) -> None:
        with self.assertRaises(config.ConfigError) as caught:
            config.from_environment({})
        self.assertIn(config.VARIABLE, str(caught.exception))
        path = bench.write(self.folder, self.values)
        self.assertEqual(config.from_environment({config.VARIABLE: str(path)}), config.load(path))

    def test_host_of_reads_the_host(self) -> None:
        self.assertEqual(config.host_of("https://Films.Example:8920/web"), "films.example")
        self.assertEqual(config.host_of("http://[fd00::7]:8096/"), "fd00::7")
        self.assertEqual(config.host_of("no address"), "")
        self.assertEqual(config.host_of("http://[broken/"), "")


if __name__ == "__main__":
    unittest.main()
