from __future__ import annotations

import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from tests.tv_games.box import BOX

from tvgames import menu, platforms, settings


def setting_values(text):
    root = ElementTree.fromstring("<all>" + text.split("\n", 1)[1] + "</all>")
    return {node.get("name"): node.get("value") for node in root}


class MenuTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.home = self.root / "home"
        self.environment = {"GAMES_NON_FREE": "no"}
        for key, name in (("GAMES_ROMS_DIR", "roms"), ("GAMES_SAVES_DIR", "saves"), ("GAMES_PICTURES_DIR", "pictures")):
            (self.root / name).mkdir()
            self.environment[key] = str(self.root / name)
        (self.root / "roms/gbc").mkdir()
        (self.root / "roms/gbc/game.gbc").write_bytes(b"")
        self.settings = self.home / "ES-DE/settings/es_settings.xml"

    def test_the_menu_lists_each_platform_with_its_starter(self):
        self.assertEqual(menu.prepare(self.home, self.environment), 1)
        root = ElementTree.fromstring((self.home / "ES-DE/custom_systems/es_systems.xml").read_text(encoding="utf-8").replace("<loadExclusive/>", ""))
        shown = {node.findtext("name"): node for node in root}
        self.assertEqual(set(shown), set(platforms.load(platforms.FILE, non_free=False)))
        self.assertTrue(shown["gbc"].findtext("command").endswith("tvgames.game gbc %ROM%"))
        self.assertIn(".gbc", shown["gbc"].findtext("extension").split())

    def test_settings_of_the_household_survive_and_the_own_ones_win(self):
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text('<?xml version="1.0"?>\n<string name="Theme" value="mine" />\n<string name="UIMode" value="full" />\n<bool name="Broken"\n', encoding="utf-8")
        menu.prepare(self.home, self.environment)
        first = self.settings.read_text(encoding="utf-8")
        values = setting_values(first)
        self.assertEqual((values["Theme"], values["UIMode"], values["ROMDirectory"]), ("mine", "kiosk", self.environment["GAMES_ROMS_DIR"]))
        menu.prepare(self.home, self.environment)
        self.assertEqual(self.settings.read_text(encoding="utf-8"), first)

    def test_the_first_start_shows_big_pictures(self):
        menu.prepare(self.home, self.environment)
        values = setting_values(self.settings.read_text(encoding="utf-8"))
        self.assertEqual((values["ThemeVariant"], values["MediaDirectory"]), ("carousel", self.environment["GAMES_PICTURES_DIR"]))

    def test_a_missing_folder_is_named(self):
        for key in ("GAMES_ROMS_DIR", "GAMES_SAVES_DIR", "GAMES_PICTURES_DIR"):
            gone = {**self.environment, key: str(self.root / "gone")}
            with self.subTest(key=key), self.assertRaises(settings.SettingsError) as caught:
                menu.prepare(self.home, gone)
            self.assertIn(key, str(caught.exception))
            self.assertIn(str(self.root / "gone"), str(caught.exception))

    def test_a_missing_setting_is_named(self):
        for key in self.environment:
            left = {name: value for name, value in self.environment.items() if name != key}
            with self.subTest(key=key), self.assertRaises(settings.SettingsError) as caught:
                menu.prepare(self.home, left)
            self.assertIn(key, str(caught.exception))

    def test_a_name_the_menu_would_hand_to_the_shell_is_refused(self):
        games = self.root / "roms/gbc"
        (games / "loop").symlink_to(games)
        (games / "Tom & Mira's $HOME (EU) [!]; #1 ~*?.gbc").write_bytes(b"")
        self.assertEqual(menu.prepare(self.home, self.environment), 2)
        (self.root / "linked").mkdir()
        (games / "more").symlink_to(self.root / "linked")
        for name in ("a`id`.gbc", "a|id.gbc", "a\\;id;.gbc", "a\nid.gbc"):
            odd = self.root / "linked" / name
            odd.write_bytes(b"")
            with self.subTest(name=name), self.assertRaises(menu.MenuError) as caught:
                menu.prepare(self.home, self.environment)
            self.assertIn(repr(name), str(caught.exception))
            odd.unlink()

    def test_no_game_at_all_is_an_error_with_the_folder(self):
        (self.root / "roms/gbc/game.gbc").unlink()
        with self.assertRaises(menu.MenuError) as caught:
            menu.prepare(self.home, self.environment)
        self.assertIn(self.environment["GAMES_ROMS_DIR"], str(caught.exception))


class SessionTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        text = (BOX / "session.sh").read_text(encoding="utf-8")
        self.menu = self.root / "menu"
        self.script = self.root / "session.sh"
        self.script.write_text(text.replace("/opt/walle-tv-games/es-de/AppRun", str(self.menu)), encoding="utf-8")

    def run_session(self, body):
        self.menu.write_text(f'#!/bin/sh\necho x >>"{self.root}/starts"\n{body}\n', encoding="utf-8")
        self.menu.chmod(0o755)
        done = subprocess.run(["bash", str(self.script)], env={"HOME": str(self.root), "PATH": "/usr/bin:/bin"}, capture_output=True, text=True, check=False)
        return done.returncode, len((self.root / "starts").read_text(encoding="utf-8").split())

    def test_quit_ends_the_session(self):
        self.assertEqual(self.run_session("exit 0"), (0, 1))

    def test_a_menu_that_crashed_comes_back(self):
        self.assertEqual(self.run_session(f'[ "$(wc -l <"{self.root}/starts")" -ge 2 ] && exit 0\nkill -SEGV $$'), (0, 2))

    def test_a_menu_that_never_starts_ends_in_an_error(self):
        self.assertEqual(self.run_session("exit 1"), (1, 3))

    def test_a_missing_menu_is_an_error(self):
        done = subprocess.run(["bash", str(self.script)], env={"HOME": str(self.root), "PATH": "/usr/bin:/bin"}, capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 1)
        self.assertIn(str(self.menu), done.stderr)


if __name__ == "__main__":
    unittest.main()
