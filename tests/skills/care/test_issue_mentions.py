import importlib.util
import unittest
from pathlib import Path

FOLDER = "inner/skills/care/walle-issue-watch/scripts"
PATH = Path(__file__).resolve().parents[3] / FOLDER / "issue_mentions.py"
SPEC = importlib.util.spec_from_file_location("issue_mentions", PATH)
WATCH = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WATCH)


class MentionTest(unittest.TestCase):
    def test_only_direct_tags(self):
        self.assertTrue(WATCH.direct("@Wallededomo, any update?", "wallededomo"))
        for text in ("untagged", "@wallededomo-other", "a@wallededomo", "> @wallededomo", "`@wallededomo`"):
            self.assertFalse(WATCH.direct(text, "wallededomo"))
