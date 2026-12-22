import json
import os
import unittest
from datetime import datetime, timedelta, timezone

from .support import DAY, NAMES, NightCase, step

import run_folder


class StartTest(NightCase):
    def test_a_completed_day_opens_a_private_run_folder(self):
        code, _output, errors = self.start()
        self.assertEqual((0, ""), (code, errors))
        self.assertTrue(self.run_path.is_dir())
        self.assertEqual(0, self.run_path.stat().st_mode & 0o077)

    def test_yesterday_is_the_last_allowed_day(self):
        now = datetime(2020, 3, 1, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(DAY, run_folder.completed_day(DAY, now))
        with self.assertRaises(run_folder.Failure):
            run_folder.completed_day(DAY, now - timedelta(seconds=1))

    def test_only_a_real_day_in_the_long_form_is_accepted(self):
        for day in ("2020-02-30", "20200229", "2020-W09-6", "yesterday", ""):
            with self.subTest(day=day):
                self.assertEqual(1, self.start(day)[0])
                self.assertFalse(self.run_path.exists())

    def test_a_missing_or_empty_name_list_stops_the_night(self):
        self.names.write_text(" \n\n", encoding="utf-8")
        self.assertEqual(1, self.start()[0])
        self.names.write_text("", encoding="utf-8")
        self.assertEqual(1, self.start()[0])
        self.names.unlink()
        code, _output, errors = self.start()
        self.assertEqual(1, code)
        self.assertIn(str(self.names), errors)
        self.assertFalse(self.run_path.exists())

    def test_a_list_line_without_a_letter_is_named_by_its_number(self):
        self.names.write_text(f"{NAMES[0]}\n---\n", encoding="utf-8")
        code, _output, errors = self.start()
        self.assertEqual(1, code)
        self.assertIn("2", errors)
        self.assertNotIn(NAMES[0], errors)

    def test_a_second_start_leaves_the_open_run_alone(self):
        self.start()
        note = self.run_path / "note"
        note.write_text("mine", encoding="utf-8")
        for day in (DAY, "2020-03-01"):
            with self.subTest(day=day):
                code, _output, errors = self.start(day)
                self.assertEqual(1, code)
                self.assertIn(f"rm -r {self.run_path}", errors)
        self.assertEqual("mine", note.read_text(encoding="utf-8"))
        self.assertEqual({"names.txt", "run"}, set(os.listdir(self.base)))

    def test_the_age_of_a_leftover_run_is_told(self):
        self.start()
        marker = self.run_path / "scratch" / "run.json"
        started = datetime.now(timezone.utc) - timedelta(hours=27, minutes=5)
        content = {"day": DAY, "started": started.isoformat()}
        marker.write_text(json.dumps(content), encoding="utf-8")
        _code, _output, errors = self.start()
        self.assertIn("27 hours and 5 minutes", errors)

    def test_a_foreign_folder_is_never_offered_for_removal(self):
        self.run_path.mkdir()
        (self.run_path / "photo").write_text("dear", encoding="utf-8")
        code, _output, errors = self.start()
        self.assertEqual(1, code)
        self.assertNotIn("rm -r", errors)
        self.assertEqual(["photo"], os.listdir(self.run_path))

    def test_a_missing_parent_folder_is_named(self):
        self.run_path = self.base / "absent" / "run"
        code, _output, errors = self.start()
        self.assertEqual(1, code)
        self.assertIn(str(self.base / "absent"), errors)


class ArgumentTest(NightCase):
    def test_a_missing_argument_is_named_and_ends_with_one(self):
        code, _output, errors = step("start", "--date", DAY, "--run", self.run_path)
        self.assertEqual(1, code)
        self.assertIn("--names", errors)

    def test_an_unknown_step_and_no_step_end_with_one(self):
        self.assertEqual(1, step("publish")[0])
        self.assertEqual(1, step()[0])

    def test_every_later_step_needs_an_open_run(self):
        self.assertEqual(1, self.text()[0])
        self.assertEqual(1, self.render()[0])
        self.assertEqual(1, self.check()[0])
        self.assertEqual(1, step("manifest", "--run", self.run_path)[0])


if __name__ == "__main__":
    unittest.main()
