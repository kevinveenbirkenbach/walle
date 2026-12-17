import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOUL = (ROOT / "inner" / "SOUL.md").read_text()
SKILL = (ROOT / "inner" / "skills" / "group-language" / "SKILL.md").read_text()


class GroupLanguageTest(unittest.TestCase):
    def test_charter_names_the_inclusive_group_language_rule(self):
        self.assertIn("inclusive agent", SOUL)
        self.assertIn("most members understand", SOUL)
        self.assertIn("you ask", SOUL)
        self.assertIn("group-language", SOUL)

    def test_charter_no_longer_follows_the_last_message_blindly(self):
        self.assertNotIn("Speak the language you are addressed in;", SOUL)

    def test_charter_keeps_code_in_english(self):
        self.assertIn("Write code, commits and pull requests in English", SOUL)

    def test_skill_has_frontmatter_and_trigger(self):
        match = re.match(r"---\nname: group-language\ndescription: (Use when .+)\n---\n", SKILL)
        self.assertIsNotNone(match)
        self.assertLessEqual(len(match.group(1)), 160)

    def test_skill_covers_choose_ask_and_explicit_setting(self):
        for part in ("## Choose", "## Ask when unsure", "explicitly always wins", "one-to-one"):
            self.assertIn(part, SKILL)

    def test_charter_requires_plain_restatement_of_foreign_orders(self):
        self.assertIn("work order", SOUL)
        self.assertIn("plain, simple words", SOUL)

    def test_skill_restates_foreign_orders_briefly(self):
        self.assertIn("## Restate foreign-language orders in plain words", SKILL)
        self.assertIn("Two to four short sentences", SKILL)
        self.assertIn("Skip it when the order already is in the group language", SKILL)

    def test_every_skill_directory_is_listed_in_the_readme(self):
        readme = (ROOT / "README.md").read_text()
        self.assertIn("inner/skills/*/SKILL.md", readme)


if __name__ == "__main__":
    unittest.main()
