import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "pr_watch", ROOT / "inner/skills/pr-watch/scripts/pr_watch.py"
)
pr_watch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pr_watch)


def fake_api(pr, runs=None, reviews=None):
    def get(path):
        if path.endswith("/check-runs"):
            return {"check_runs": runs or []}
        if path.endswith("/reviews"):
            return reviews or []
        return pr

    return get


def pull(**over):
    base = {
        "title": "t",
        "state": "open",
        "merged": False,
        "head": {"sha": "abc"},
        "comments": 0,
        "review_comments": 0,
    }
    base.update(over)
    return base


class PrWatchTest(unittest.TestCase):
    def test_unchanged_pr_stays_silent_and_listed(self):
        get = fake_api(pull())
        state = {"o/r#1": pr_watch.snapshot("o/r#1", get)}
        lines, kept = pr_watch.check(state, get)
        self.assertEqual(lines, [])
        self.assertIn("o/r#1", kept)

    def test_new_comment_is_reported_and_baseline_updated(self):
        state = {"o/r#1": pr_watch.snapshot("o/r#1", fake_api(pull()))}
        lines, kept = pr_watch.check(state, fake_api(pull(comments=2)))
        self.assertIn("comments 0->2", lines[0])
        self.assertEqual(kept["o/r#1"]["comments"], 2)
        again, _ = pr_watch.check(kept, fake_api(pull(comments=2)))
        self.assertEqual(again, [])

    def test_new_commit_and_failed_check_are_reported(self):
        state = {"o/r#1": pr_watch.snapshot("o/r#1", fake_api(pull()))}
        run = [{"status": "completed", "conclusion": "failure"}]
        lines, _ = pr_watch.check(state, fake_api(pull(head={"sha": "def"}), run))
        self.assertIn("head abc->def", lines[0])
        self.assertIn("checks none->failure", lines[0])

    def test_merged_pr_is_removed_from_the_list(self):
        state = {"o/r#1": pr_watch.snapshot("o/r#1", fake_api(pull()))}
        lines, kept = pr_watch.check(state, fake_api(pull(state="closed", merged=True)))
        self.assertTrue(lines[0].startswith("MERGED o/r#1"))
        self.assertEqual(kept, {})

    def test_closed_unmerged_pr_is_removed_too(self):
        state = {"o/r#1": pr_watch.snapshot("o/r#1", fake_api(pull()))}
        lines, kept = pr_watch.check(state, fake_api(pull(state="closed")))
        self.assertTrue(lines[0].startswith("CLOSED o/r#1"))
        self.assertEqual(kept, {})

    def test_api_error_keeps_the_entry(self):
        def broken(path):
            raise OSError("down")

        old = {"title": "t"}
        lines, kept = pr_watch.check({"o/r#1": old}, broken)
        self.assertTrue(lines[0].startswith("ERROR o/r#1"))
        self.assertEqual(kept, {"o/r#1": old})

    def test_parse_ref_accepts_url_and_short_form(self):
        self.assertEqual(pr_watch.parse_ref("o/r#6"), "o/r#6")
        self.assertEqual(
            pr_watch.parse_ref("https://github.com/o/r/pull/6"), "o/r#6"
        )
        with self.assertRaises(SystemExit):
            pr_watch.parse_ref("nonsense")

    def test_cli_add_check_and_merge_cycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            pr_watch.STATE = Path(tmp) / "state.json"
            pr_watch.main(["x", "add", "o/r#1"], fake_api(pull()))
            self.assertIn("o/r#1", pr_watch.load())
            pr_watch.main(["x", "check"], fake_api(pull(state="closed", merged=True)))
            self.assertEqual(pr_watch.load(), {})


class CronModeTest(unittest.TestCase):
    def test_cron_prints_nothing_when_unchanged(self):
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as tmp:
            pr_watch.STATE = Path(tmp) / "state.json"
            pr_watch.main(["x", "add", "o/r#1"], fake_api(pull()))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                pr_watch.main(["x", "cron"], fake_api(pull()))
            self.assertEqual(out.getvalue().strip(), "")
            with contextlib.redirect_stdout(out):
                pr_watch.main(["x", "cron"], fake_api(pull(comments=1)))
            self.assertIn("CHANGED o/r#1", out.getvalue())


if __name__ == "__main__":
    unittest.main()
