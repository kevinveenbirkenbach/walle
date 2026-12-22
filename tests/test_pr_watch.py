import contextlib
import importlib
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "inner" / "skills" / "pr-watch" / "scripts"
sys.path.insert(0, str(SCRIPTS))

pr_watch = importlib.import_module("pr_watch")

PULL = "https://github.com/o/r/pull/7"
ACCOUNTS = ("walle", ["operator", "robot[bot]"])
RED = {"status": "completed", "conclusion": "failure"}
GREEN = {"status": "completed", "conclusion": "success"}
RUNNING = {"status": "in_progress", "conclusion": None}


class GitHub:
    def __init__(self):
        self.listed = True
        self.updated = "1"
        self.pull = {"state": "open", "merged": False, "head": {"sha": "a"}}
        self.rows = {"issues/7/comments": [], "pulls/7/comments": [], "pulls/7/reviews": []}
        self.runs = {"a": []}

    def write(self, login, kind, body):
        rows = self.rows[kind]
        rows.append({"html_url": f"{PULL}#{kind}-{len(rows)}", "user": {"login": login}, "body": body})
        self.updated += "1"
        return rows[-1]["html_url"]

    def comment(self, login):
        return self.write(login, "issues/7/comments", "text")

    def push(self, head, *runs):
        self.pull["head"]["sha"] = head
        self.runs[head] = list(runs)
        self.updated += "1"

    def get(self, path):
        if path.startswith("/search/"):
            found = [{"html_url": PULL, "updated_at": self.updated}]
            return {"items": found if self.listed else []}
        name, _, query = path.removeprefix("/repos/o/r/").partition("?")
        if name == "pulls/7":
            return self.pull
        page = int(re.search(r"&page=(\d+)", query).group(1))
        part = slice((page - 1) * pr_watch.PAGE_SIZE, page * pr_watch.PAGE_SIZE)
        if name in self.rows:
            return self.rows[name][part]
        return {"check_runs": self.runs[name.split("/")[1]][part]}


class PrWatchTest(unittest.TestCase):
    def setUp(self):
        self.github = GitHub()
        self.state = {}

    def news(self):
        lines, self.state = pr_watch.check(self.github.get, self.state, ACCOUNTS)
        return lines

    def test_nothing_new_says_nothing(self):
        self.assertEqual(self.news(), [])
        self.assertEqual(self.news(), [])

    def test_a_known_accounts_comment_is_named_once_and_own_ones_never(self):
        self.github.comment("walle")
        addresses = [self.github.write("operator", kind, "text") for kind in self.github.rows]
        lines = self.news()
        self.assertEqual(len(lines), len(addresses))
        for address, line in zip(addresses, lines, strict=True):
            self.assertIn(address, line)
        self.assertEqual(self.news(), [])

    def test_strangers_are_counted_without_the_address_of_their_comment(self):
        written = [self.github.comment("stranger"), self.github.comment("other")]
        (line,) = self.news()
        self.assertTrue(line.endswith(" 2"))
        self.assertFalse([address for address in written if address in line])

    def test_a_comment_of_a_deleted_account_counts_as_a_strangers(self):
        self.github.comment("gone")
        self.github.rows["issues/7/comments"][0]["user"] = None
        (line,) = self.news()
        self.assertTrue(line.endswith(" 1"))

    def test_a_review_without_text_is_no_news(self):
        self.github.write("operator", "pulls/7/reviews", "")
        self.assertEqual(self.news(), [])

    def test_comments_beyond_the_first_page_are_read(self):
        for _ in range(pr_watch.PAGE_SIZE + 1):
            self.github.comment("operator")
        self.assertEqual(len(self.news()), pr_watch.PAGE_SIZE + 1)

    def test_each_result_of_a_commit_is_reported_once_and_running_checks_never(self):
        self.github.push("b", GREEN, RUNNING)
        self.assertEqual(self.news(), [])
        self.github.runs["b"] = [GREEN, RED]
        self.assertEqual(self.news(), [f"RED {PULL}"])
        self.assertEqual(self.news(), [])
        self.github.push("c", RED)
        self.assertEqual(self.news(), [f"RED {PULL}"])
        self.github.push("d", GREEN)
        self.assertEqual(self.news(), [f"GREEN {PULL}"])

    def test_a_finished_pull_request_is_reported_once_and_forgotten(self):
        for merged, word in ((True, "MERGED"), (False, "CLOSED")):
            with self.subTest(word):
                self.setUp()
                self.news()
                self.github.listed = False
                self.github.pull |= {"state": "closed", "merged": merged}
                self.assertEqual(self.news(), [f"{word} {PULL}"])
                self.assertEqual(self.news(), [])

    def test_an_open_pull_request_missing_in_the_search_stays_watched(self):
        self.news()
        self.github.listed = False
        self.assertEqual(self.news(), [])
        self.assertIn(PULL, self.state)

    def test_the_state_file_carries_the_news_over_to_the_next_run(self):
        self.github.comment("operator")
        with tempfile.TemporaryDirectory() as folder:
            argv = ["--state", f"{folder}/new/state.json", "--author", "walle", "--known", "operator"]
            shown = []
            for _ in range(2):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    pr_watch.main(argv, self.github.get)
                shown.append(out.getvalue())
        self.assertEqual(len(shown[0].splitlines()), 1)
        self.assertEqual(shown[1], "")
