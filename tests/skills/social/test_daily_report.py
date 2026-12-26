import importlib.util
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

FOLDER = "inner/skills/care/walle-mastodon-reshare/walle-daily-report/scripts"
PATH = Path(__file__).resolve().parents[3] / FOLDER / "daily_report.py"
SPEC = importlib.util.spec_from_file_location("daily_report", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class Walle:
    def __init__(self):
        self.statuses = []

    def post(self, path, key, body):
        status = {"id": str(len(self.statuses) + 1), "content": body["status"], "in_reply_to_id": body["in_reply_to_id"],
                  "created_at": "2026-12-26T00:01:00Z", "reblog": None, "replies_count": 0, "mentions": []}
        self.statuses.append(status)
        return status

    def get(self, path, **parameters):
        return {"id": "walle"} if path == "v1/accounts/lookup" else self.statuses[::-1]


class ReportTest(unittest.TestCase):
    def test_no_part_of_an_earlier_report_counts_as_an_answer(self):
        walle = Walle()
        login = types.SimpleNamespace(connect=lambda: walle)
        with patch.dict(sys.modules, {"mastodon_login": login}):
            MODULE.send("2026-12-25", "\n".join([f"📋 {MODULE.TITLE} 2026-12-25", *["Zeile des Berichts"] * 60]))
            self.assertEqual(3, len(walle.statuses))
            walle.post("v1/statuses", "answer", {"status": "Gern geschehen", "in_reply_to_id": "99"})
            private, _ = MODULE.mastodon(MODULE.period("2026-12-26"))
        self.assertIn("1 Antworten", private[0])
        self.assertIn("0 Beiträge", private[0])

    def test_only_matrix_receives_room_names(self):
        with patch.object(MODULE, "SOURCES", (MODULE.chats,)), patch.object(MODULE, "rooms", return_value={"id": "Private room"}):
            with patch.object(MODULE.sqlite3, "connect") as connect:
                database = connect.return_value.__enter__.return_value
                database.execute.return_value.fetchall.return_value = [("matrix", "id", 2)]
                private, summary = MODULE.report("2026-12-26")
        self.assertIn("Private room", private)
        self.assertNotIn("Private room", summary)
        self.assertIn("Gespräche: 1", summary)

    def test_only_the_answers_of_that_day_are_counted(self):
        span = MODULE.period("2026-12-26")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.db"
            database = sqlite3.connect(path)
            database.executescript(Path(__file__).with_name("report.sql").read_text(encoding="utf-8"))
            database.close()
            with patch.object(MODULE, "DATABASE", path.as_uri()), patch.object(MODULE, "rooms", return_value={}):
                private, summary = MODULE.chats(span)
        self.assertEqual(private, ["Gespräche:", "  • Matrix: 2 Antworten"])
        self.assertEqual(summary, ["Gespräche: 1"])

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
