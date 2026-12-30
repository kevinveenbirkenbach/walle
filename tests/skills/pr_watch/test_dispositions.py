import importlib
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[3] / "inner/skills/walle-pr-watch/scripts"
sys.path.insert(0, str(SCRIPTS))


class DispositionTest(unittest.TestCase):
    def test_receipt_is_not_an_answer(self):
        self.assertTrue((SCRIPTS / "dispositions.py").is_file(), "missing review ledger")
        ledger = importlib.import_module("dispositions")
        book = {}
        url = "https://github.com/o/r/pull/7#discussion_r43"
        row = {"html_url": url, "body": "check this", "user": {"login": "reviewer"}}
        first = ledger.observe(book, row)
        self.assertEqual("pending", ledger.observe(book, row)["status"])
        ledger.finish(first, "answered", "reply", "")
        self.assertEqual("answered", ledger.observe(book, row)["status"])
        revised = ledger.observe(book, dict(row, body="another question"))
        self.assertEqual("pending", revised["status"])
        self.assertEqual("reply", first["reply"])
        with self.assertRaises(ValueError):
            ledger.finish(revised, "fixed", "reply", "")
        ledger.finish(revised, "fixed", "reply", "a" * 40)
        self.assertEqual("fixed", revised["status"])
        self.assertNotIn("another question", str(book))
