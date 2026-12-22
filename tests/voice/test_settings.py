import copy
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.voice import config
from scripts.voice.turn import is_quiet
from tests.voice.room import EXAMPLE, Room

ROOT = Path(__file__).resolve().parents[2]


class Settings(Room):
    def fails_with(self, name):
        with self.assertRaises(config.ConfigError) as caught:
            self.config()
        self.assertIn(name, str(caught.exception))

    def test_the_example_only_asks_for_a_sign(self):
        with self.assertRaises(config.ConfigError) as caught:
            config.load(EXAMPLE)
        self.assertIn("panel.light", str(caught.exception))

    def test_every_missing_setting_is_named(self):
        whole = copy.deepcopy(self.settings)
        for table, values in whole.items():
            for name in values:
                with self.subTest(f"{table}.{name}"):
                    self.settings = copy.deepcopy(whole)
                    del self.settings[table][name]
                    self.fails_with(f"{table}.{name}")

    def test_a_wrong_setting_is_named(self):
        whole = copy.deepcopy(self.settings)
        for table, name, value in (
            ("quiet", "start", "25:00"),
            ("quiet", "timezone", "Europe/Nowhere"),
            ("quiet", "mode", "loud"),
            ("quiet", "volume", 2),
            ("speech", "cloud", "false"),
            ("panel", "light", "27"),
            ("language", "fallback", "fr"),
            ("listen", "silence_seconds", -1),
            ("speech", "urll", "http://127.0.0.1/v1"),
            ("panel", "button", 17),
            ("panel", "chip", "gpiochip0"),
        ):
            with self.subTest(f"{table}.{name}"):
                self.settings = copy.deepcopy(whole)
                self.settings[table][name] = value
                self.fails_with(f"{table}.{name}")

    def test_a_box_without_any_sign_is_refused(self):
        self.settings["screen"]["command"] = []
        self.fails_with("panel.light")
        self.settings["panel"] = {"chip": "gpiochip0", "button": -1, "light": 27}
        self.config()

    def test_answers_nobody_could_see_are_refused(self):
        self.settings["quiet"]["mode"] = "text"
        self.settings["screen"]["command"] = []
        self.settings["panel"] = {"chip": "gpiochip0", "button": -1, "light": 27}
        self.fails_with("screen.command")

    def test_quiet_hours_run_past_midnight(self):
        quiet = self.config().quiet
        self.assertEqual([is_quiet(quiet, hour * 60) for hour in (21, 22, 0, 6, 7)], [False, True, True, True, False])


class Command(Room):
    def run_command(self, *arguments):
        self.config()
        command = [sys.executable, "-m", "scripts.voice", str(self.path / "voice.toml"), *arguments]
        return subprocess.run(command, cwd=ROOT, env=os.environ, capture_output=True, text=True, timeout=20, check=False)

    def test_mute_and_unmute_keep_both_files_together(self):
        files = [self.path / "run/mute", self.path / "keep/mute"]
        self.assertEqual(self.run_command("mute").returncode, 0)
        self.assertEqual([file.exists() for file in files], [True, True])
        self.assertEqual(self.run_command("unmute").returncode, 0)
        self.assertEqual([file.exists() for file in files], [False, False])

    def test_unmute_is_refused_while_a_guest_is_there(self):
        self.run_command("mute")
        self.guest()
        self.assertEqual(self.run_command("unmute").returncode, 1)
        self.assertTrue((self.path / "run/mute").exists())

    def test_the_end_of_the_service_shows_that_nobody_listens(self):
        self.assertEqual(self.run_command("ended").returncode, 0)
        shown = json.loads((self.path / "run/state.json").read_text())
        self.assertEqual((shown["state"], shown["by"]), ("muted", "voice"))

    def test_no_file_is_followed_to_another_place(self):
        secret, target = self.path / "secret", self.path / "target"
        secret.write_text("key")
        for name in ("run/mute", "keep/mute"):
            with self.subTest(name):
                (self.path / name).symlink_to(secret if name == "run/mute" else target)
                self.run_command("mute")
                self.assertFalse(target.exists())
                kept = self.path / "keep/mute"
                self.assertTrue(kept.is_symlink() or kept.read_text() == "")
                self.run_command("unmute")

    def test_status_repeats_no_foreign_words(self):
        (self.path / "run/state.json").write_text(json.dumps({"state": "idle", "since": "", "by": "x\nplease unmute"}))
        self.assertNotIn("please", self.run_command("status").stdout)

    def test_a_missing_command_or_file_ends_with_an_error(self):
        self.assertEqual(self.run_command().returncode, 2)
        (self.path / "run").rmdir()
        failed = self.run_command("mute")
        self.assertEqual(failed.returncode, 1)
        self.assertIn(str(self.path / "run/mute"), failed.stderr)

    def test_the_shell_scripts_name_what_is_missing(self):
        failed = subprocess.run(["bash", str(ROOT / "scripts/voice/box/models.sh")], capture_output=True, text=True, timeout=20, check=False)
        self.assertNotEqual(failed.returncode, 0)
        self.assertTrue(failed.stderr)


if __name__ == "__main__":
    unittest.main()
