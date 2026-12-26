import re
import unittest
from pathlib import Path

import yaml

SKILLS = Path(__file__).resolve().parents[3] / "inner" / "skills"


class Names(unittest.TestCase):
    def test_every_skill_of_walle_can_be_told_from_the_skills_of_others(self):
        pages = sorted(SKILLS.rglob("SKILL.md"))
        folders = [page.parent.name for page in pages]
        self.assertEqual([], [folder for folder in folders if not re.fullmatch(r"walle(-[a-z0-9]+){2,}", folder)])
        self.assertEqual(folders, [yaml.safe_load(page.read_text(encoding="utf-8").split("---\n")[1])["name"] for page in pages])


if __name__ == "__main__":
    unittest.main()
