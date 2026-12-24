import importlib.util
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

PATH = Path(__file__).resolve().parents[3] / "inner/skills/care/walle-mastodon-reshare/scripts/post_thought.py"
SPEC = importlib.util.spec_from_file_location("post_thought", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

NOW = 1798110000


def signed(thought):
    return f"{thought} {MODULE.SIGNATURE}"


GOOD = signed('A pause is the cheapest safety feature I know, and I "forget" it most often.')


class PostThoughtTest(unittest.TestCase):
    def send(self, text, recent):
        self.client = Mock()
        self.client.get.return_value = recent
        self.client.post.return_value = {"url": "address"}
        return MODULE.publish(self.client, text, NOW)

    def test_a_thought_is_posted_unchanged(self):
        self.assertEqual(self.send(GOOD, []), "address")
        path, key, body = self.client.post.call_args.args
        self.assertEqual((path, key, body["status"]), ("v1/statuses", "walle-thought-2026122411", GOOD))

    def test_code_leftovers_and_bad_texts_are_refused(self):
        for text in ("+ JSON.stringify(DRAFT) +", signed("Today I thought about ${text} and then about my wheels again"),
                     signed("Today I thought about undefined and then about my wheels again"), "", MODULE.SIGNATURE,
                     signed("Hello."), signed("word " * 60), "[CRON_FAILURE]",
                     signed("Look at https://example.org for everything I think about wheels")):
            with self.subTest(text), self.assertRaises(ValueError):
                self.send(text, [])

    def test_a_duplicate_and_a_quick_second_post_are_skipped(self):
        old = {"content": "<p>" + GOOD.replace('"', "&quot;") + "</p>", "created_at": "2026-12-23T00:00:00.000+00:00"}
        self.assertEqual(self.send(GOOD, [old]), "skip: duplicate")
        fresh = {"content": "<p>other</p>", "created_at": "2026-12-24T10:50:00.000+00:00"}
        self.assertEqual(self.send(GOOD, [fresh]), "skip: too soon")
        self.client.post.assert_not_called()

    def test_only_a_fresh_draft_is_read(self):
        with TemporaryDirectory() as name:
            path = Path(name) / "run.md"
            for answer, expected in ((GOOD, GOOD), ("[SILENT]", None)):
                path.write_text("## Prompt" + MODULE.RESPONSE + "old" + MODULE.RESPONSE + "\n" + answer + "\n")
                os.utime(path, (NOW, NOW))
                self.assertEqual(MODULE.newest_draft(Path(name), NOW), expected)
            self.assertIsNone(MODULE.newest_draft(Path(name), NOW + MODULE.MAX_AGE + 1))
