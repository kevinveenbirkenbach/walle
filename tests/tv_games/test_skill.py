from __future__ import annotations

import re
import unittest

import yaml

from tests.tv_games.box import BOX, SKILL


class SkillTest(unittest.TestCase):
    def test_each_skill_is_named_like_its_folder(self):
        for name in ("tv-games", "game-night"):
            with self.subTest(name=name):
                text = (SKILL.parent / name / "SKILL.md").read_text(encoding="utf-8")
                self.assertEqual(yaml.safe_load(text.split("---\n")[1])["name"], name)

    def test_the_unit_reads_only_settings_the_example_names(self):
        named = set(re.findall(r"^(GAMES_\w+)=", (BOX / "games.env.example").read_text(encoding="utf-8"), re.MULTILINE))
        used = set()
        for path in [SKILL / "install.sh", *BOX.glob("*.sh"), *BOX.glob("tvgames/*.py")]:
            used |= set(re.findall(r"\bGAMES_[A-Z_]+\b", path.read_text(encoding="utf-8")))
        self.assertEqual(used, named)


if __name__ == "__main__":
    unittest.main()
