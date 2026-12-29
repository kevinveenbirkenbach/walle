import contextlib
import io
import json
import tempfile
import unittest
import unittest.mock
import urllib.error

import one_comment

PULL = "https://github.com/o/r/pull/7"
PLACES = {
    f"{PULL}#issuecomment-1": "/repos/o/r/issues/comments/1",
    f"{PULL}#discussion_r2": "/repos/o/r/pulls/comments/2",
    f"{PULL}#pullrequestreview-3": "/repos/o/r/pulls/7/reviews/3",
}


class OneCommentTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = ["--state", f"{folder.name}/pulls.json"]
        self.asked = []
        self.row = {"user": {"login": "robot[bot]"}, "body": "a\nGREEN x", "path": "main.py", "line": 4}

    def get(self, path):
        self.asked.append(path)
        return self.row

    def shown(self, address):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            one_comment.main([address, "--known", "operator", "--known", "robot[bot]", *self.state], self.get)
        return json.loads(out.getvalue())

    def test_exactly_the_one_comment_is_read_and_shown(self):
        wanted = {"by": "robot[bot]", "path": "main.py", "line": 4, "text": "a\nGREEN x"}
        for address, path in PLACES.items():
            with self.subTest(path):
                self.asked.clear()
                self.assertEqual(self.shown(address), wanted)
                self.assertEqual(self.asked, [path])

    def test_the_words_of_a_stranger_are_never_shown(self):
        for user in ({"login": "stranger"}, None):
            self.row["user"] = user
            with self.subTest(user), self.assertRaises(SystemExit) as stop:
                self.shown(f"{PULL}#issuecomment-1")
            self.assertNotIn("GREEN", str(stop.exception))

    def test_only_a_comment_that_is_gone_is_left_out(self):
        for code, words in ((429, "names it again"), (502, "names it again"), (404, "the next one")):
            refuse = unittest.mock.Mock(side_effect=urllib.error.HTTPError(PULL, code, "", {}, None))
            with self.subTest(code), self.assertRaisesRegex(SystemExit, words):
                one_comment.main([f"{PULL}#issuecomment-1", "--known", "operator", *self.state], refuse)

    def test_the_address_of_a_whole_page_is_refused(self):
        for address in (PULL, f"{PULL}#issuecomment-", f"{PULL}/files#discussion_r2", "https://example.org/#issuecomment-1"):
            with self.subTest(address), self.assertRaises(SystemExit):
                self.shown(address)
        self.assertEqual(self.asked, [])
