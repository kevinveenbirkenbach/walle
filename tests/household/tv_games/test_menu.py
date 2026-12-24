from __future__ import annotations

import tempfile
import unittest
import xml.etree.ElementTree as ElementTree
from pathlib import Path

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
        (games / "Tom & Mira's $HOME (EU) [!]; #1 100% ~*?.gbc").write_bytes(b"")
        self.assertEqual(menu.prepare(self.home, self.environment), 2)
        (self.root / "linked").mkdir()
        (games / "more").symlink_to(self.root / "linked")
        for name in ("a`id`.gbc", "a|id.gbc", "a\\;id;.gbc", "a\nid.gbc", "$(id) %BASENAME%.gbc", ";id;%ROMRAW%.gbc"):
            odd = self.root / "linked" / name
            odd.write_bytes(b"")
            with self.subTest(name=name), self.assertRaises(menu.MenuError) as caught:
                menu.prepare(self.home, self.environment)
            self.assertIn(repr(name), str(caught.exception))
            odd.unlink()

    def test_two_games_that_would_share_a_saved_game_are_named(self):
        games = self.root / "roms/gbc"
        (games / "EU").mkdir()
        for name in ("game.gb", "GAME.zip", "EU/game.gbc"):
            twin = games / name
            twin.write_bytes(b"")
            with self.subTest(name=name), self.assertRaises(menu.MenuError) as caught:
                menu.prepare(self.home, self.environment)
            self.assertIn(str(twin), str(caught.exception))
            self.assertIn(str(games / "game.gbc"), str(caught.exception))
            twin.unlink()

    def test_the_same_name_is_fine_on_another_platform_and_on_a_file_that_is_no_game(self):
        (self.root / "roms/gb").mkdir()
        (self.root / "roms/gb/game.gb").write_bytes(b"")
        (self.root / "roms/gbc/game.txt").write_bytes(b"")
        self.assertEqual(menu.prepare(self.home, self.environment), 2)

    def test_no_game_at_all_is_an_error_with_the_folder(self):
        (self.root / "roms/gbc/game.gbc").unlink()
        with self.assertRaises(menu.MenuError) as caught:
            menu.prepare(self.home, self.environment)
        self.assertIn(self.environment["GAMES_ROMS_DIR"], str(caught.exception))


if __name__ == "__main__":
    unittest.main()
