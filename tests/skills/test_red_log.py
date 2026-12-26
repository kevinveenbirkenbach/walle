import contextlib
import importlib
import io
import json
import os
import sys
import unittest
import unittest.mock
import urllib.error
import urllib.request
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "inner" / "skills" / "walle-pr-watch" / "scripts"
sys.path.insert(0, str(SCRIPTS))

red_log = importlib.import_module("red_log")

LOG = (
    "2026-12-23T20:00:00.1Z Set up job\n"
    "2026-12-23T20:00:01.1Z \x1b[31mValueError: broken\x1b[0m\n"
    "2026-12-23T20:00:02.1Z a.py:3: clean.comment [medium] Remove it\n"
    "2026-12-23T20:00:03.1Z ValueError: broken\n"
    "2026-12-23T20:00:04.1Z Clean up\n"
)


def check(number, conclusion, slug):
    return {
        "id": number,
        "name": f"check {number}",
        "status": "completed" if conclusion else "in_progress",
        "conclusion": conclusion,
        "html_url": f"https://github.com/o/r/runs/{number}",
        "app": {"slug": slug},
        "output": {"summary": "a summary"},
    }


class TestRedLog(unittest.TestCase):
    def setUp(self):
        self.checks = []
        self.logs = {}

    def read(self, path):
        if path == "/repos/o/r/pulls/7":
            return json.dumps({"head": {"sha": "abc"}})
        if path.startswith("/repos/o/r/commits/abc/check-runs"):
            return json.dumps({"check_runs": self.checks})
        if path not in self.logs:
            raise urllib.error.HTTPError(path, 410, "gone", {}, None)
        return self.logs[path]

    def printed(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            for bad in red_log.failed(self.read, "o/r", "7"):
                red_log.show(self.read, "o/r", bad, 10)
        return out.getvalue().splitlines()

    def test_only_red_checks_are_shown_and_running_ones_are_counted(self):
        self.checks = [check(1, "success", "github-actions"), check(2, None, "github-actions")]
        self.assertEqual(self.printed(), ["abc: 2 checks, 1 still running"])

    def test_a_log_is_cut_to_its_telling_lines(self):
        self.checks = [check(3, "failure", "github-actions")]
        self.logs["/repos/o/r/actions/jobs/3/logs"] = LOG
        expected = ["ValueError: broken", "a.py:3: clean.comment [medium] Remove it"]
        self.assertEqual(self.printed()[3:], expected)

    def test_a_log_without_a_known_word_shows_its_end(self):
        self.assertEqual(red_log.telling("one\ntwo\nthree\n", 2), ["two", "three"])

    def test_a_lost_log_and_a_foreign_check_do_not_stop_the_rest(self):
        self.checks = [check(4, "failure", "github-actions"), check(5, "failure", "other")]
        printed = self.printed()
        self.assertIn("log not readable: HTTP 410", printed)
        self.assertEqual(printed[-1], "a summary")

    def test_the_token_never_follows_a_redirect(self):
        with unittest.mock.patch.dict(os.environ, {"GITHUB_TOKEN": "dummy"}):
            asked = red_log.question("/log")
        self.assertTrue(asked.has_header("Authorization"))
        followed = urllib.request.HTTPRedirectHandler().redirect_request(
            asked, None, 302, "Found", {}, "https://other.test/log"
        )
        self.assertFalse(followed.has_header("Authorization"))
