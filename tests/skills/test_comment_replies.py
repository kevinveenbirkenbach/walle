import importlib.util
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

PATH = Path(__file__).resolve().parents[2] / "inner/skills/care/walle-comment-reply/scripts/comment_replies.py"
SPEC = importlib.util.spec_from_file_location("comment_replies", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def comment(number):
    return {"network": "mastodon", "reply_to": str(number), "video": "", "author": str(number), "post": "p", "text": "secret raw text"}


class CommentReplyTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "state.json"
        self.state = MODULE.load_state(self.path)

    def test_links_mentions_and_skip_are_refused(self):
        for answer in ("SKIP", "see https://x.test", "hi @someone", "call 1234567", "", "x" * 400):
            self.assertEqual(MODULE.checked(answer), "")

    def test_reply_is_signed(self):
        self.assertTrue(MODULE.checked("Beep!").endswith(MODULE.SIGNATURE))

    def test_raw_comment_never_reaches_the_output(self):
        ready = MODULE.drafts([comment(1)], self.state, lambda text: "Beep!", [])
        self.assertNotIn("secret raw text", str(ready))

    def test_each_comment_is_answered_once(self):
        seen = self.state
        self.assertEqual(len(MODULE.drafts([comment(1)], seen, lambda text: "Beep!", [])), 1)
        self.assertEqual(MODULE.drafts([comment(1)], seen, lambda text: "Beep!", []), [])

    def test_run_is_capped(self):
        ready = MODULE.drafts([comment(n) for n in range(20)], self.state, lambda text: "Beep!", [])
        self.assertEqual(len(ready), MODULE.PER_RUN)
    def test_failure_does_not_block_the_next_comment(self):
        def model(text):
            if text == "broken":
                raise RuntimeError("private detail")
            return "Beep!"

        state = self.state
        failed = []
        comments = [comment(1) | {"text": "broken"}, comment(2)]
        for attempt in range(4):
            ready = MODULE.drafts(comments, state, model, failed)
            self.assertEqual([item["reply_to"] for item in ready], ["2"] if not attempt else [])
        self.assertEqual(len(failed), 3)
        self.assertNotIn("private detail", str(failed))

    def run_batch(self, comments):
        state = MODULE.load_state(self.path)
        result = MODULE.drafts(comments, state, lambda text: "Beep!", [])
        self.path.write_text(json.dumps(state))
        return [r["reply_to"] for r in result]

    def test_limit_is_per_author_and_post_across_runs(self):
        items = [comment(i) | {"author": "same"} for i in range(4)]
        self.assertEqual(self.run_batch(items[:2]), ["0", "1"])
        self.assertEqual(self.run_batch([items[2], items[3] | {"post": "other"}, comment(4)]), ["3", "4"])

    def test_global_daily_limit_and_reset(self):
        items = [comment(i) for i in range(25)]
        self.assertEqual(sum(len(self.run_batch(items)) for _ in range(5)), 20)
        state = json.loads(self.path.read_text())
        state["day"] = "2000-01-01"
        self.path.write_text(json.dumps(state))
        self.assertEqual(len(self.run_batch(items)), 5)
