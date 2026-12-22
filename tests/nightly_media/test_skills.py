import re
import shlex
import unittest

from ruamel.yaml import YAML

from .support import ROOT

import nightly

SKILLS = ("walle-nightly-media", "walle-good-night-story", "walle-daily-reflection")
PIECES = SKILLS[1:]
LONGEST_RUN_HOURS = 2


def read_skill(name):
    """Args:
        name: folder name of the skill.

    Returns:
        The header as a dict and the text below it.
    """
    path = ROOT / "inner" / "skills" / name / "SKILL.md"
    _empty, header, body = path.read_text(encoding="utf-8").split("---\n", 2)
    return YAML(typ="safe").load(header), body


def table(body):
    """Args:
        body: text of a skill.

    Returns:
        The rows of its table as a dict of the first two cells.
    """
    rows = re.findall(r"^\| (.+?) \| (.+?) \|$", body, re.M)
    return {key.replace("`", ""): value.replace("`", "") for key, value in rows}


class SkillTest(unittest.TestCase):
    def test_every_header_is_strict_yaml_and_names_its_folder(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                header, _body = read_skill(name)
                self.assertEqual(name, header["name"])
                self.assertIsInstance(header["description"], str)

    def test_every_written_command_is_understood_by_the_program(self):
        seen = set()
        numbers = {"$MIN_WORDS", "$MAX_WORDS", "$MIN_SECONDS", "$MAX_SECONDS"}
        for name in SKILLS:
            for line in re.findall(r"nightly\.py\" (.+)", read_skill(name)[1]):
                words = ["1" if word in numbers else word for word in shlex.split(line)]
                with self.subTest(line=line):
                    seen.add(nightly.parse(words).step)
        self.assertEqual(set(nightly.COMMANDS), seen)

    def test_the_pieces_never_share_a_folder_or_a_time(self):
        first, second = (table(read_skill(name)[1]) for name in PIECES)
        self.assertNotEqual(first["RUN"], second["RUN"])
        self.assertNotEqual(first["TARGET"], second["TARGET"])
        hours = [int(piece["Schedule"].split()[1]) for piece in (first, second)]
        gap = (hours[1] - hours[0]) % 24
        self.assertGreater(min(gap, 24 - gap), LONGEST_RUN_HOURS)


if __name__ == "__main__":
    unittest.main()
