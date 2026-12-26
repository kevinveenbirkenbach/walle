import os
import shlex
import subprocess
import time
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone

import run_folder

from ._support import (
    BODY,
    DAY,
    NAMES,
    PROGRAM,
    SECONDS,
    TEMPLATE,
    TITLE,
    NightCase,
    run_alone,
    step,
)


class StartTest(NightCase):
    def test_a_completed_day_opens_a_private_run_folder(self):
        code, _output, errors = self.start(DAY)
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
        self.assertEqual(1, self.start(DAY)[0])
        self.names.write_text("", encoding="utf-8")
        self.assertEqual(1, self.start(DAY)[0])
        self.names.unlink()
        code, _output, errors = self.start(DAY)
        self.assertEqual(1, code)
        self.assertIn(str(self.names), errors)
        self.assertFalse(self.run_path.exists())

    def test_a_list_line_that_is_not_one_name_is_told_by_its_number(self):
        for line in (
            "---",
            "Tamsin, Ode",
            "Tamsin (guest)",
            "Tamsin - guest",
            "Tamsin and Ode",
            "Tamsin lamp@example.org",
            "+49 170 0000000 Tamsin",
        ):
            with self.subTest(line=line):
                self.names.write_text(f"{NAMES[0]}\n{line}\n", encoding="utf-8")
                code, _output, errors = self.start(DAY)
                self.assertEqual(1, code)
                self.assertRegex(errors, r"\b2\b")
                self.assertNotIn("Tamsin", errors)

    def test_a_long_divider_in_the_list_is_refused_at_once(self):
        paths = ("--names", self.names, "--run", self.run_path)
        for line in (f"guests {'_' * 80} :", "a_" * 40 + "a (x)", "_" * 5000 + ":"):
            with self.subTest(line=line[:20]):
                self.names.write_text(f"{NAMES[0]}\n{line}\n", encoding="utf-8")
                code, errors = run_alone("start", "--date", DAY, *paths)
                self.assertEqual(1, code)
                self.assertRegex(errors, r"\b2\b")

    def test_addresses_and_numbers_stand_next_to_the_names(self):
        others = ("lamp@example.org", "+49 170 0000000", "Straße des 17. Juni")
        self.names.write_text("\n".join((*others, NAMES[0])), encoding="utf-8")
        self.assertEqual((0, ""), self.start(DAY)[::2])

    def test_a_list_without_any_name_stops_the_night(self):
        self.names.write_text("lamp@example.org\n0170 0000000\n", encoding="utf-8")
        self.assertEqual(1, self.start(DAY)[0])

    def test_usual_ways_to_write_one_name_are_accepted(self):
        lines = ("Ode O’Quill", "J. R. Wrenfield", "Anne-Tamsin", "tamsin_7", " Zé ")
        lines += (
            "_tamsin",
            "tamsin_",
            "ode__quill",
            "7tamsin",
            "Tamsin Jr.",
            "_.tamsin",
        )
        lines += ("tamsin_.wren", "tamsin._", "tamsin_-wren", "Andy Orwell")
        self.names.write_text("\n".join(lines), encoding="utf-8")
        self.assertEqual((0, ""), self.start(DAY)[::2])

    def test_a_second_start_leaves_the_open_run_alone(self):
        self.start(DAY)
        note = self.run_path / "note"
        note.write_text("mine", encoding="utf-8")
        for day in (DAY, "2020-03-01"):
            with self.subTest(day=day):
                code, _output, errors = self.start(day)
                self.assertEqual(1, code)
                self.assertIn(str(self.run_path), errors)
        self.assertEqual("mine", note.read_text(encoding="utf-8"))
        self.assertEqual({"names.txt", "run"}, set(os.listdir(self.base)))

    def test_a_rival_that_starts_a_moment_earlier_keeps_the_run(self):
        rename = os.rename

        def rival_first(source, target):
            with unittest.mock.patch("os.rename", rename):
                self.assertEqual(0, self.start("2020-02-28")[0])
            rename(source, target)

        with unittest.mock.patch("os.rename", rival_first):
            self.assertEqual(1, self.start(DAY)[0])
        self.assertEqual("2020-02-28", run_folder.load(self.run_path).day)
        self.assertEqual({"names.txt", "run"}, set(os.listdir(self.base)))

    def test_the_age_of_a_leftover_run_is_told(self):
        self.start(DAY)
        marker = self.run_path / run_folder.MARKER
        past = time.time() - (27 * 60 + 5) * 60
        for content in (DAY, ""):
            with self.subTest(content=content):
                marker.write_text(content, encoding="utf-8")
                os.utime(marker, (past, past))
                code, _output, errors = self.start(DAY)
                self.assertEqual(1, code)
                self.assertRegex(errors, r"\b27\b.*\b5\b")

    def test_a_leftover_run_is_cleared_as_the_message_says(self):
        self.start(DAY)
        (self.run_path / "note").write_text("old", encoding="utf-8")
        message = self.start(DAY)[2]
        command = shlex.split(message[message.index("python3") :])
        done = subprocess.run(command, capture_output=True, check=False)
        self.assertEqual(0, done.returncode)
        self.assertEqual(["names.txt"], os.listdir(self.base))
        self.assertEqual(0, self.start(DAY)[0])

    def hidden(self):
        return [name for name in os.listdir(self.base) if name.startswith(".")]

    def leave_a_rest(self):
        self.start(DAY)
        (self.run_path / "note").write_text("private", encoding="utf-8")
        with unittest.mock.patch("shutil.rmtree", side_effect=OSError("stopped")):
            self.assertEqual(1, step("clear", "--run", self.run_path)[0])
        self.assertEqual(1, len(self.hidden()))

    def test_a_second_clear_finishes_a_stopped_one(self):
        self.leave_a_rest()
        self.assertEqual(0, step("clear", "--run", self.run_path)[0])
        self.assertEqual(["names.txt"], os.listdir(self.base))
        self.assertEqual(1, step("clear", "--run", self.run_path)[0])

    def test_the_next_start_removes_what_a_stopped_clear_left(self):
        self.leave_a_rest()
        self.assertEqual(0, self.start(DAY)[0])
        self.assertEqual([], self.hidden())

    def test_the_next_clear_removes_every_rest_and_the_run(self):
        self.leave_a_rest()
        run_folder.beside(self.run_path, "old").mkdir()
        self.assertEqual(0, self.start(DAY)[0])
        run_folder.beside(self.run_path, "old").mkdir()
        self.assertEqual(0, step("clear", "--run", self.run_path)[0])
        self.assertEqual(["names.txt"], os.listdir(self.base))

    def test_only_an_old_rest_of_a_stopped_start_is_removed(self):
        with (
            unittest.mock.patch("os.rename", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.start(DAY)
        (rest,) = self.hidden()
        self.assertEqual(0, self.start(DAY)[0])
        self.assertEqual([rest], self.hidden())
        past = time.time() - 3 * 60 * 60
        os.utime(self.base / rest, (past, past))
        self.assertEqual(0, step("clear", "--run", self.run_path)[0])
        self.assertEqual([], self.hidden())

    def test_a_hidden_link_is_never_followed(self):
        target = self.base / "kept"
        target.mkdir()
        link = run_folder.beside(self.run_path, "old")
        link.symlink_to(target)
        self.assertEqual(0, self.start(DAY)[0])
        self.assertEqual(0, step("clear", "--run", self.run_path)[0])
        self.assertTrue(target.is_dir())
        self.assertTrue(link.is_symlink())

    def test_hidden_folders_of_others_stay(self):
        others = {".run-backup", ".run-old-notes", ".runner-old-" + "a" * 32}
        for name in others:
            (self.base / name).mkdir()
        self.assertEqual(0, self.start(DAY)[0])
        self.assertEqual(0, step("clear", "--run", self.run_path)[0])
        self.assertEqual(others, set(self.hidden()))

    def test_an_emptied_scratch_folder_does_not_lose_the_lock(self):
        self.start(DAY)
        for path in (self.run_path / "scratch").iterdir():
            path.unlink()
        self.assertEqual(1, self.start(DAY)[0])
        self.assertEqual(0, step("clear", "--run", self.run_path)[0])

    def test_a_foreign_folder_is_never_cleared(self):
        self.run_path.mkdir()
        (self.run_path / "photo").write_text("dear", encoding="utf-8")
        self.assertEqual(1, self.start(DAY)[0])
        link = self.base / "link"
        link.symlink_to(self.run_path)
        for path in (self.run_path, link, self.base, self.base / "absent"):
            with self.subTest(path=path.name):
                self.assertEqual(1, step("clear", "--run", path)[0])
        self.assertEqual(["photo"], os.listdir(self.run_path))

    def test_a_link_to_a_run_is_not_cleared(self):
        self.start(DAY)
        (self.base / "link").symlink_to(self.run_path)
        before = set(os.listdir(self.base))
        self.assertEqual(1, step("clear", "--run", self.base / "link")[0])
        self.assertEqual(before, set(os.listdir(self.base)))
        self.assertEqual(DAY, run_folder.load(self.run_path).day)

    def test_a_missing_parent_folder_is_named(self):
        self.run_path = self.base / "absent" / "run"
        code, _output, errors = self.start(DAY)
        self.assertEqual(1, code)
        self.assertIn(str(self.base / "absent"), errors)


class ProcessTest(NightCase):
    def test_the_program_tells_its_result_by_exit_code_and_one_line(self):
        paths = ["--names", str(self.names), "--run", str(self.run_path)]
        for code in (0, 1):
            with self.subTest(code=code):
                done = subprocess.run(
                    [*PROGRAM, "start", "--date", DAY, *paths],
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(code, done.returncode)
                lines = [len(part.splitlines()) for part in (done.stdout, done.stderr)]
                self.assertEqual([1 - code, code], lines)


class ArgumentTest(NightCase):
    def test_a_missing_argument_is_named_and_ends_with_one(self):
        code, _output, errors = step("start", "--date", DAY, "--run", self.run_path)
        self.assertEqual(1, code)
        self.assertIn("--names", errors)

    def test_an_unknown_step_and_no_step_end_with_one(self):
        self.assertEqual(1, step("publish")[0])
        self.assertEqual(1, step()[0])

    def test_every_later_step_needs_an_open_run(self):
        self.assertEqual(1, self.text(TITLE, BODY)[0])
        self.assertEqual(1, self.render("sofa", TEMPLATE)[0])
        self.assertEqual(1, self.check(SECONDS)[0])
        self.assertEqual(1, self.manifest(SECONDS)[0])


if __name__ == "__main__":
    unittest.main()
