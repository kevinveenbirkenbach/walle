import importlib.util
import unittest
from pathlib import Path

FOLDER = "inner/skills/care/walle-mastodon-reshare/walle-daily-report/scripts"
PATH = Path(__file__).resolve().parents[3] / FOLDER / "daily_report.py"
SPEC = importlib.util.spec_from_file_location("daily_report", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ReportTest(unittest.TestCase):
    def test_the_day_is_the_berlin_day(self):
        span = MODULE.period("2026-12-26")
        self.assertTrue(MODULE.inside("2026-12-25T23:00:00Z", span))
        self.assertFalse(MODULE.inside("2026-12-26T23:00:00Z", span))

    def test_only_the_operator_is_mentioned_and_posts_fit(self):
        posts = MODULE.direct_posts("\n".join(["Antwort an @somebody@example.org"] * 40))
        self.assertGreater(len(posts), 1)
        for post in posts:
            self.assertLessEqual(len(post), MODULE.LIMIT)
            self.assertTrue(post.startswith(MODULE.OPERATOR))
            self.assertNotIn("@somebody", post)


if __name__ == "__main__":
    unittest.main()
