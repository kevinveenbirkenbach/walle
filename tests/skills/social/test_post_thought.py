import importlib.util
import json
import unittest
from pathlib import Path

PATH = Path(__file__).resolve().parents[3] / "inner/skills/care/walle-mastodon-reshare/scripts/post_thought.py"
SPEC = importlib.util.spec_from_file_location("post_thought", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

HOUR = "2026122411"


def signed(thought):
    return f"{thought} {MODULE.SIGNATURE}"


GOOD = signed('A pause is the cheapest safety feature I know, and I "forget" it most often.')


class PostThoughtTest(unittest.TestCase):
    def test_a_thought_reaches_the_page_unchanged(self):
        code = MODULE.script(GOOD, HOUR)
        self.assertIn(f"text={json.dumps(GOOD)};", code)
        self.assertIn(f'"walle-thought-{HOUR}"', code)

    def test_code_leftovers_are_refused(self):
        for leftover in ("+ JSON.stringify(DRAFT) +", "Today I thought about ${text} and then about my wheels again",
                         "Today I thought about undefined and then about my wheels again",
                         "{{ thought }} is what I wanted to say about my small wheels"):
            for text in (leftover, signed(leftover)):
                with self.subTest(text), self.assertRaises(ValueError):
                    MODULE.script(text, HOUR)

    def test_empty_long_and_linking_texts_are_refused(self):
        for text in ("", MODULE.SIGNATURE, signed("Hello."), signed("word " * 60),
                     signed("Look at https://example.org for everything I think about wheels")):
            with self.subTest(text), self.assertRaises(ValueError):
                MODULE.script(text, HOUR)

    def test_a_placeholder_in_the_text_is_not_filled(self):
        text = signed("I read the word __KEY__ on a sign today and wondered which door it opens")
        self.assertIn(json.dumps(text), MODULE.script(text, HOUR))

    def test_the_hour_is_checked(self):
        with self.assertRaises(ValueError):
            MODULE.script(GOOD, "now")
