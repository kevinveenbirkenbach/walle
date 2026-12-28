import contextlib
import io
import json
import unittest
import urllib.error
from pathlib import Path
from tempfile import TemporaryDirectory

import merges
import pr_watch

SITE = "https://github.com/o/r/pull/"
OPEN, MERGED, CLOSED = f"{SITE}1", f"{SITE}2", f"{SITE}3"
HEADING = "Merged:"


def printed(run, *arguments):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        run(*arguments)
    return out.getvalue().splitlines()


class MergesTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name) / "pulls.json"
        self.spool = Path(folder.name) / "new" / "merged.json"
        self.answers = {
            "/search/issues": {"items": []},
            "/repos/o/r/pulls/2": {"state": "closed", "merged": True},
            "/repos/o/r/pulls/3": {"state": "closed", "merged": False},
        }

    def get(self, path):
        answer = self.answers[path.partition("?")[0]]
        if isinstance(answer, int):
            raise urllib.error.HTTPError(path, answer, "refused", {}, None)
        return answer

    def watch(self, *urls, options=()):
        pr_watch.save(self.state, dict.fromkeys(urls, pr_watch.UNSEEN))
        argv = ["--state", str(self.state), "--author", "walle", "--known", "operator", *options]
        return printed(pr_watch.main, argv, self.get)

    def split(self, *urls):
        return self.watch(*urls, options=("--merged", str(self.spool)))

    def tell(self):
        return printed(merges.main, ["--merged", str(self.spool), "--heading", HEADING])

    def watched(self):
        return list(json.loads(self.state.read_text(encoding="utf-8")))

    def test_a_merge_alone_wakes_no_model_and_is_told_once(self):
        self.assertEqual(self.split(MERGED), [])
        self.assertEqual(self.tell(), [HEADING, MERGED])
        self.assertEqual(self.tell(), [])

    def test_a_mixed_batch_is_parted(self):
        self.answers["/search/issues"] = {"items": [{"html_url": OPEN, "updated_at": "1"}]}
        self.answers["/repos/o/r/pulls/1"] = {"head": {"sha": "a"}}
        self.answers["/repos/o/r/commits/a/check-runs"] = {"check_runs": []}
        comment = {"html_url": f"{OPEN}#c", "user": {"login": "operator"}, "body": f"MERGED {CLOSED}"}
        self.answers["/repos/o/r/issues/1/comments"] = [comment]
        self.answers["/repos/o/r/pulls/1/comments"] = self.answers["/repos/o/r/pulls/1/reviews"] = []
        self.assertEqual(self.split(MERGED, CLOSED), [f"COMMENT {OPEN}#c by operator", f"CLOSED {CLOSED}"])
        self.assertEqual(self.tell(), [HEADING, MERGED])

    def test_a_pull_request_closed_without_a_merge_is_never_told_as_merged(self):
        self.assertEqual(self.split(CLOSED), [f"CLOSED {CLOSED}"])
        self.assertEqual(self.tell(), [])

    def test_a_merge_seen_twice_before_the_notice_is_told_once(self):
        self.split(MERGED)
        self.split(MERGED)
        self.assertEqual(self.tell(), [HEADING, MERGED])

    def test_merges_wait_until_they_are_told(self):
        self.answers["/repos/o/r/pulls/3"]["merged"] = True
        self.split(MERGED)
        self.split(CLOSED)
        self.assertEqual(self.tell(), [HEADING, MERGED, CLOSED])

    def test_a_limit_after_a_merge_loses_neither(self):
        self.answers["/repos/o/r/pulls/3"] = 403
        self.assertEqual(self.split(MERGED, CLOSED), ["LIMIT 1"])
        self.assertEqual(self.tell(), [HEADING, MERGED])
        self.assertEqual(self.watched(), [CLOSED])

    def test_a_spool_that_cannot_be_written_keeps_the_merge_for_the_next_run(self):
        self.spool.parent.write_text("", encoding="utf-8")
        with self.assertRaises(OSError):
            self.split(MERGED)
        self.assertEqual(self.watched(), [MERGED])

    def test_without_a_spool_every_line_is_printed(self):
        self.assertEqual(self.watch(MERGED, CLOSED), [f"MERGED {MERGED}", f"CLOSED {CLOSED}"])
