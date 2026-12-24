import importlib.util
import unittest
from pathlib import Path

PATH = Path(__file__).resolve().parents[2] / "inner/skills/home/comment-replies/scripts/comment_replies.py"
SPEC = importlib.util.spec_from_file_location("comment_replies", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def comment(number):
    return {"network": "mastodon", "reply_to": str(number), "video": "", "post": "p", "text": "secret raw text"}


class CommentReplyTest(unittest.TestCase):
    def test_links_mentions_and_skip_are_refused(self):
        for answer in ("SKIP", "see https://x.test", "hi @someone", "call 1234567", "", "x" * 400):
            self.assertEqual(MODULE.checked(answer), "")

    def test_reply_is_signed(self):
        self.assertTrue(MODULE.checked("Beep!").endswith(MODULE.SIGNATURE))

    def test_raw_comment_never_reaches_the_output(self):
        ready = MODULE.drafts([comment(1)], set(), lambda text: "Beep!")
        self.assertNotIn("secret raw text", str(ready))

    def test_each_comment_is_answered_once(self):
        seen = set()
        self.assertEqual(len(MODULE.drafts([comment(1)], seen, lambda text: "Beep!")), 1)
        self.assertEqual(MODULE.drafts([comment(1)], seen, lambda text: "Beep!"), [])

    def test_run_is_capped(self):
        ready = MODULE.drafts([comment(n) for n in range(20)], set(), lambda text: "Beep!")
        self.assertEqual(len(ready), MODULE.PER_RUN)
