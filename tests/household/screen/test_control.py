from __future__ import annotations

import fcntl
import functools
import json
import os
import stat
import tempfile
import threading
import time
import unittest
import unittest.mock
from dataclasses import replace
from pathlib import Path

from scripts.household.screen import control


class ControlFile(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.path = self.folder / control.FILE_NAME

    def plant(self, text: str) -> None:
        self.path.write_text(text, encoding="utf-8")
        self.path.chmod(control.MODE)

    def test_reset_writes_the_face(self) -> None:
        written = control.reset(self.folder, 42.0)
        self.assertEqual(written, control.read(self.folder))
        self.assertEqual((written.show, written.run, written.card, written.alarm, written.news), ("face", "", "", "", 42.0))

    def test_update_writes_what_the_change_returns(self) -> None:
        control.reset(self.folder, 1.0)
        after = control.update(self.folder, lambda current: replace(current, show="photos", news=2.0))
        self.assertEqual(after, control.read(self.folder))
        self.assertEqual((after.show, after.news), ("photos", 2.0))

    def test_refused_change_leaves_the_file_alone(self) -> None:
        control.reset(self.folder, 1.0)
        before = self.path.read_bytes()

        def refuse(current: control.Control) -> control.Control:
            raise ValueError(current.show)

        with self.assertRaises(ValueError):
            control.update(self.folder, refuse)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual([entry.name for entry in self.folder.iterdir()], [control.FILE_NAME])

    def test_updates_at_the_same_time_all_count(self) -> None:
        control.reset(self.folder, 0.0)

        def work() -> None:
            for _ in range(25):
                control.update(self.folder, lambda current: replace(current, news=current.news + 1))

        workers = [threading.Thread(target=work) for _ in range(8)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        self.assertEqual(control.read(self.folder).news, 200.0)

    def test_group_may_write_the_file(self) -> None:
        control.reset(self.folder, 1.0)
        mode = stat.S_IMODE(self.path.stat().st_mode)
        self.assertTrue(mode & stat.S_IWGRP)
        self.assertFalse(mode & stat.S_IWOTH)

    def test_missing_file_is_an_error_that_names_it(self) -> None:
        with self.assertRaises(control.ControlError) as caught:
            control.read(self.folder)
        self.assertIn(str(self.path), str(caught.exception))
        with self.assertRaises(control.ControlError):
            control.update(self.folder, lambda current: current)
        self.assertFalse(self.path.exists())

    def test_malformed_file_is_an_error(self) -> None:
        good = '{"show": "face", "run": "", "card": "", "alarm": "", "card_until": 0, "news": 0, "guests": "", "keys": "", "keys_at": 0, "asked": 0}'
        broken = (
            "",
            "{",
            "[]",
            '"face"',
            '{"show": "face"}',
            good.replace('"face"', '"cinema"'),
            good.replace('"alarm": ""', '"alarm": "rain"'),
            good.replace('"news": 0', '"news": "now"'),
            good.replace('"run": ""', '"run": 7'),
            good.replace('"guests": ""', '"guests": 7'),
            good.replace('"guests": ""', f'"guests": "{"x" * (control.VISIT_LIMIT + 1)}"'),
            good.replace(', "guests": ""', ""),
            good.replace('"keys": ""', '"keys": "tab  enter"'),
            good.replace('"keys": ""', '"keys": "a"'),
            good.replace('"keys": ""', '"keys": 7'),
            good.replace('"keys": ""', f'"keys": "{" ".join(["tab"] * (control.KEY_LIMIT + 1))}"'),
            good.replace('"keys_at": 0', '"keys_at": -1'),
            good.replace('"asked": 0', '"asked": "now"'),
            good.replace(', "asked": 0', ""),
            good.replace("}", ', "more": 1}'),
        )
        self.plant(good)
        self.assertEqual(control.read(self.folder).show, "face")
        for text in broken:
            with self.subTest(text=text[:30]):
                self.plant(text)
                with self.assertRaises(control.ControlError):
                    control.read(self.folder)

    def test_values_no_control_file_may_have_are_an_error(self) -> None:
        control.reset(self.folder, 1.0)
        good = json.loads(self.path.read_text(encoding="utf-8"))
        odd = (
            {"run": "menu.service\nforged line"},
            {"run": "-H"},
            {"card": "x" * (control.CARD_LIMIT + 1)},
            {"card": "bell\x07"},
            {"show": "cinema"},
            {"alarm": "rain"},
            {"card_until": True},
            {"news": float("nan")},
            {"news": float("inf")},
            {"news": -1.0},
            {"card_until": 10**400},
        )
        for change in odd:
            with self.subTest(change=change):
                self.plant(json.dumps({**good, **change}))
                with self.assertRaises(control.ControlError):
                    control.read(self.folder)

    def test_deeply_nested_or_huge_file_is_an_error_and_never_a_crash(self) -> None:
        for text in ("[" * 200000, json.dumps({"show": "x" * (control.LIMIT + 1)})):
            with self.subTest(size=len(text)):
                self.plant(text)
                with self.assertRaises(control.ControlError):
                    control.read(self.folder)

    def test_link_in_place_of_the_file_is_never_followed(self) -> None:
        control.reset(self.folder, 1.0)
        secret = self.folder / "secret"
        self.path.rename(secret)
        self.path.symlink_to(secret)
        with self.assertRaises(control.ControlError):
            control.read(self.folder)

    def test_pipe_in_place_of_the_file_is_an_error_and_never_a_wait(self) -> None:
        os.mkfifo(self.path)
        with self.assertRaises(control.ControlError):
            control.read(self.folder)

    def test_writing_never_goes_through_a_link_somebody_planted(self) -> None:
        victim = self.folder / "victim"
        victim.write_text("keep me", encoding="utf-8")
        self.path.symlink_to(victim)
        for name in (f".{control.FILE_NAME}.{os.getpid()}", f".{control.FILE_NAME}"):
            (self.folder / name).symlink_to(victim)
        control.reset(self.folder, 1.0)
        control.update(self.folder, lambda current: replace(current, show="off"))
        self.assertEqual(victim.read_text(encoding="utf-8"), "keep me")
        self.assertFalse(self.path.is_symlink())
        self.assertEqual(control.read(self.folder).show, "off")

    def test_file_closed_to_the_group_is_an_error(self) -> None:
        control.reset(self.folder, 1.0)
        self.path.chmod(0o600)
        with self.assertRaises(control.ControlError):
            control.read(self.folder)
        control.reset(self.folder, 2.0)
        self.assertEqual(control.read(self.folder).news, 2.0)

    def test_folder_in_place_of_the_file_is_moved_aside_by_the_next_write(self) -> None:
        self.path.mkdir()
        (self.path / "stays").write_text("x", encoding="utf-8")
        with self.assertRaises(control.ControlError):
            control.read(self.folder)
        control.reset(self.folder, 3.0)
        self.assertEqual(control.read(self.folder).news, 3.0)

    def test_change_that_no_reader_would_take_is_never_written(self) -> None:
        control.reset(self.folder, 1.0)
        before = self.path.read_bytes()
        for change in ({"run": "two\nlines"}, {"card": "x" * (control.CARD_LIMIT + 1)}, {"show": "cinema"}, {"news": float("inf")}):
            with self.subTest(change=change), self.assertRaises(control.ControlError):
                control.update(self.folder, functools.partial(replace, **change))
        self.assertEqual(self.path.read_bytes(), before)

    def test_missing_folder_is_an_error_that_names_it(self) -> None:
        missing = self.folder / "nowhere"
        for write in (lambda: control.reset(missing, 1.0), lambda: control.update(missing, lambda current: current)):
            with self.assertRaises(control.ControlError) as caught:
                write()
            self.assertIn(str(missing), str(caught.exception))

    def test_writing_leaves_no_draft_behind(self) -> None:
        control.reset(self.folder, 1.0)
        control.update(self.folder, lambda current: replace(current, show="off"))
        self.assertEqual([entry.name for entry in self.folder.iterdir()], [control.FILE_NAME])

    def test_folder_locked_by_another_program_is_an_error_after_the_lock_time(self) -> None:
        control.reset(self.folder, 1.0)
        holder = os.open(self.folder, os.O_RDONLY)
        self.addCleanup(os.close, holder)
        fcntl.flock(holder, fcntl.LOCK_EX)
        with unittest.mock.patch.object(control, "LOCK_SECONDS", 0.2):
            started = time.monotonic()
            with self.assertRaises(control.ControlError):
                control.update(self.folder, lambda current: current)
        self.assertLess(time.monotonic() - started, 3)
        self.assertEqual(control.read(self.folder).show, "face")

    def test_to_face_drops_program_card_and_alarm(self) -> None:
        busy = control.Control(show="films", run="menu.service", card="x", alarm="fire", card_until=9.0, news=1.0, guests="2026-01-01T10:00:00Z", keys="tab enter", keys_at=0.0, asked=2.0)
        self.assertEqual(control.to_face(busy, 5.0), replace(control.first(5.0), asked=2.0))


if __name__ == "__main__":
    unittest.main()
