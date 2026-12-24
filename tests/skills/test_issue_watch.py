import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "inner/skills/care/walle-issue-watch/scripts"))
import issue_watch as watch


class WatchTest(unittest.TestCase):
    url = "https://github.com/example/project/issues/1"

    def test_idle_and_deduplication(self):
        fetch = Mock(return_value=({"state": "open", "updated_at": "a"}, "tag"))
        state = {}
        self.assertEqual(watch.scan([self.url] * 2, state, fetch), [])
        fetch.assert_called_once()
        fetch.return_value = None
        self.assertEqual(watch.scan([self.url], state, fetch), [])
        self.assertEqual(fetch.call_args.args[1], "tag")

    def test_close_then_quiet(self):
        fetch = Mock(return_value=({"state": "closed", "updated_at": "b"}, "tag2"))
        state = {self.url: ["open", "a", "tag"]}
        self.assertIn(self.url, watch.scan([self.url], state, fetch)[0])
        self.assertEqual(watch.scan([self.url], state, fetch), [])

    def test_error_does_not_hide_other_updates(self):
        fetch = Mock(side_effect=[OSError(), ({"state": "open", "updated_at": "b"}, "tag2")])
        state = {self.url: ["open", "a", "tag"]}
        lines = watch.scan([self.url + "2", self.url], state, fetch)
        self.assertEqual(len(lines), 2)
        self.assertIn(self.url, lines[1])
        self.assertNotIn(self.url + "2", state)

    def test_reject_profile(self):
        with self.assertRaises(ValueError):
            watch.scan(["https://github.com/example"], {}, Mock())
