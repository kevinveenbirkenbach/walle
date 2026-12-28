import json
import shutil

import log_reader
import verdict

from ._support import Bench


class LogTest(Bench):
    def cases(self):
        return log_reader.read(self.log.parent, self.triggers)[0]

    def rotate(self):
        self.log.rename(self.log.with_name("agent.log.1"))
        self.log.touch()

    def test_a_rotated_log_counts_nothing_twice(self):
        self.rounds(2, 100000, 5)
        self.main("run")
        shutil.copy(self.log, self.log.with_name("agent.log.1"))
        self.assertEqual(self.why(), verdict.FEW)
        self.assertEqual(self.last_row()["cases"], 3)
        self.rotate()
        self.assertEqual(self.why(), verdict.FEW)

    def test_cases_add_up_after_the_log_has_dropped_them(self):
        self.rounds(2, 100000, 5)
        self.main("run")
        self.log.write_text("", encoding="utf-8")
        self.rounds(1, 100000, 5)
        self.assertEqual((self.why(), self.value), (verdict.OFTEN, 350000))

    def test_a_chat_that_was_never_compacted_gives_no_case(self):
        self.call(100000, 2.0)
        self.assertEqual(self.cases(), [])

    def test_a_call_that_was_under_way_does_not_count(self):
        self.compact("post_tool", 300000)
        self.call(290000, 90.0)
        self.call(100000, 2.0)
        self.assertEqual(self.cases()[0]["floor"], None)
        self.call(101000, 2.0)
        self.assertEqual(self.cases()[0]["floor"], 100000)

    def test_one_number_that_is_too_large_is_no_compaction_without_effect(self):
        self.compact("gateway_hygiene", 231200)
        self.call(600000, 2.0)
        self.call(100000, 2.0)
        self.assertEqual(self.cases()[0]["floor"], 100000)

    def test_compactions_without_effect_are_told_once_and_raise_nothing(self):
        self.rounds(3, 310000, 2)
        self.assertIn("3 der letzten 4", self.main("run"))
        self.assertEqual(self.value, 300000)
        self.rounds(3, 310000, 2)
        self.assertEqual((self.main("run"), self.value), ("", 300000))
        self.rounds(25, 100000, 30)
        self.assertEqual(self.main("run"), "")
        self.rounds(3, 310000, 2)
        self.assertNotEqual(self.main("run"), "")

    def test_a_damaged_state_is_set_aside_and_told_once(self):
        self.state.mkdir(parents=True)
        for text in ("{", json.dumps({"limit": 300000, "since": "2026-12-28 12:08:00"})):
            (self.state / "state.json").write_text(text, encoding="utf-8")
            self.assertNotEqual(self.main("run"), "")
            self.assertEqual((self.state / "state.damaged").read_text(encoding="utf-8"), text)
            self.assertEqual((self.main("run"), self.value), ("", 300000))

    def test_records_of_an_unknown_form_are_counted(self):
        self.write("context compression attempt telemetry: {")
        self.write('context compression attempt telemetry: {"commit_status": "committed"}')
        self.write('context compression attempt telemetry: {"commit_status": "aborted"}')
        self.main("run")
        self.assertEqual(self.last_row()["unread"], 2)

    def test_without_a_log_the_check_fails(self):
        self.log.unlink()
        with self.assertRaises(FileNotFoundError):
            self.main("run")
        self.assertFalse(self.state.exists())
