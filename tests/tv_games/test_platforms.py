from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.tv_games.box import BOX, NAMES

from tvgames import platforms


def names(file):
    return set((NAMES / file).read_text(encoding="utf-8").split())


def ask(*words):
    return subprocess.run([sys.executable, str(BOX / "tvgames/platforms.py"), *words], capture_output=True, text=True, check=False)


class MappingTest(unittest.TestCase):
    def setUp(self):
        self.all = platforms.load(platforms.FILE, non_free=True)

    def test_the_menu_knows_every_folder(self):
        self.assertEqual(set(self.all) - names("es-de-3.5.0.txt"), set())

    def test_the_browser_games_know_every_folder(self):
        self.assertEqual({platform.browser for platform in self.all.values()} - names("emulatorjs-4.3.0-pre.txt"), set())

    def test_every_package_is_pinned(self):
        pinned = {line.split("\t")[0]: line.split("\t") for line in (BOX / "downloads.tsv").read_text(encoding="utf-8").splitlines()}
        for platform in self.all.values():
            with self.subTest(folder=platform.folder):
                self.assertRegex(pinned[platform.package][2], r"\A[0-9a-f]{64}\Z")

    def test_an_emulator_that_is_not_free_software_needs_a_yes(self):
        free = platforms.load(platforms.FILE, non_free=False)
        self.assertNotIn("megadrive", free)
        self.assertIn("megadrive", self.all)
        self.assertEqual({platform.component for platform in free.values()}, {"main"})

    def test_the_script_reads_the_same_list(self):
        self.assertEqual(ask("folders", "yes").stdout.split(), list(self.all))
        self.assertEqual(ask("non-free-packages", "no").stdout, "")
        self.assertEqual(ask("non-free-packages", "yes").stdout.split(), ["libretro-genesisplusgx"])
        both = ask("packages", "yes").stdout.split() + ask("non-free-packages", "yes").stdout.split()
        self.assertEqual(set(both), {platform.package for platform in self.all.values()})

    def test_a_missing_argument_is_an_error(self):
        for words in ((), ("folders",), ("folders", "maybe"), ("other", "yes")):
            with self.subTest(words=words):
                done = ask(*words)
                self.assertEqual((done.returncode, done.stdout), (2, ""))


class FolderTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.all = platforms.load(platforms.FILE, non_free=True)

    def put(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
        return path

    def test_only_files_the_platform_can_play_are_games(self):
        wanted = [self.put("gbc/a.gbc"), self.put("gbc/more/b.GBC"), self.put("nes/c.zip")]
        self.put("gbc/a.sav")
        self.put("gbc/a.nes")
        self.put("other/a.gbc")
        self.assertEqual(platforms.games(self.root, self.all), sorted(wanted))

    def test_a_broken_list_is_named(self):
        broken = self.root / "platforms.json"
        for content in ("{", "[]", '{"nes": {}}', json.dumps({"nes": {**json.loads(platforms.FILE.read_text())["nes"], "component": "x"}})):
            broken.write_text(content, encoding="utf-8")
            with self.subTest(content=content[:20]), self.assertRaises(platforms.PlatformError) as caught:
                platforms.load(broken, non_free=True)
            self.assertIn(str(broken), str(caught.exception))
        with self.assertRaises(platforms.PlatformError):
            platforms.load(self.root / "absent.json", non_free=True)


if __name__ == "__main__":
    unittest.main()
