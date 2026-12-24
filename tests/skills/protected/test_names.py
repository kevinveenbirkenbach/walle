import unittest
from pathlib import Path

import yaml

SKILLS = Path(__file__).resolve().parents[3] / "inner" / "skills"


class Names(unittest.TestCase):
    def test_every_skill_of_walle_can_be_told_from_the_skills_of_others(self):
        for page in sorted(SKILLS.rglob("SKILL.md")):
            with self.subTest(page.parent.name):
                name = yaml.safe_load(page.read_text(encoding="utf-8").split("---\n")[1])["name"]
                self.assertEqual(name, page.parent.name)
                self.assertRegex(name, r"^walle(-[a-z0-9]+){2,}$")


if __name__ == "__main__":
    unittest.main()
