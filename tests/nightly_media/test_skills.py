import os
import re
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

import nightly
from ruamel.yaml import YAML

from . import SKILL

SKILLS = ("walle-nightly-media", "walle-good-night-story", "walle-daily-reflection")
PIECES = SKILLS[1:]
LONGEST_RUN_HOURS = 2
WORDS_PER_MINUTE = (133, 142)
TITLE_WORDS = (1, 12)


def read_skill(name):
    """Args:
        name: folder name of the skill, the pieces lie in the shared one.

    Returns:
        The header as a dict and the text below it.
    """
    folder = SKILL if name == SKILL.name else SKILL / name
    path = folder / "SKILL.md"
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


def section(body, title):
    """Args:
        body: text of a skill.
        title: heading of the wanted section.

    Returns:
        The text of the section.
    """
    return body.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]


def model_calls(text):
    """Args:
        text: a part of a skill.

    Returns:
        The lines that call Hermes.
    """
    return re.findall(r"^ *(.*hermes chat .*)$", text, re.M)


class SkillTest(unittest.TestCase):
    def call(self, command, base):
        """Args:
            command: a line of the skill that calls Hermes.
            base: path of an empty folder for a false Hermes.

        Returns:
            The exit code, the folder of the call and its arguments.
        """
        tool = base / "hermes"
        tool.write_text('#!/bin/sh\npwd > "$0.log"\nprintf "%s\\n" "$@" >> "$0.log"\n')
        tool.chmod(0o700)
        known = {"PROVIDER": "a-provider", "MODEL": "a-model", "TMPDIR": str(base)}
        env = {"PATH": f"{base}:{os.environ['PATH']}", **known}
        done = subprocess.run(["bash", "-c", command], env=env, check=False)
        folder, *words = Path(f"{tool}.log").read_text(encoding="utf-8").split("\n")
        return done.returncode, folder, words

    def test_the_set_up_can_ask_a_model_before_any_run_exists(self):
        body = read_skill(SKILLS[0])[1]
        (trial,) = model_calls(section(body, "Once, before the first night"))
        (nightly_call,) = model_calls(section(body, "2. Text"))
        with tempfile.TemporaryDirectory() as folder:
            code, place, words = self.call(trial, Path(folder).resolve())
            self.assertEqual(0, code)
            self.assertTrue(place.startswith(f"{Path(folder).resolve()}/"))
        self.assertIn("a-provider", words)
        self.assertIn("a-model", words)
        flags = [re.sub(r'-q ".*" --', "--", line) for line in (trial, nightly_call)]
        flags = [line.split("&& ")[1].split(" >")[0] for line in flags]
        self.assertEqual(flags[0], flags[1])

    def test_a_text_of_the_asked_length_fits_into_words_and_seconds(self):
        for name in PIECES:
            body = read_skill(name)[1]
            values = table(body)
            words, seconds = (
                [int(part) for part in values[f"MIN_{kind}, MAX_{kind}"].split(", ")]
                for kind in ("WORDS", "SECONDS")
            )
            found = re.search(
                r"([\d,]+) to ([\d,]+) words", section(body, "Prompt rules")
            )
            asked = [int(part.replace(",", "")) for part in found.groups()]
            with self.subTest(skill=name, asked=asked):
                self.assertLessEqual(words[0], asked[0])
                self.assertLessEqual(asked[1], words[1])
                slow, fast = WORDS_PER_MINUTE
                shortest = (asked[0] + TITLE_WORDS[0]) * 60 / fast
                longest = (asked[1] + TITLE_WORDS[1]) * 60 / slow
                self.assertLessEqual(seconds[0], shortest)
                self.assertLessEqual(longest, seconds[1])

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
