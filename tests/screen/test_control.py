from __future__ import annotations

import stat
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path

from scripts.screen import control


class ControlFile(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.path = self.folder / control.FILE_NAME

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
        good = '{"show": "face", "run": "", "card": "", "alarm": "", "card_until": 0, "news": 0}'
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
            good.replace("}", ', "more": 1}'),
        )
        self.path.write_text(good, encoding="utf-8")
        self.assertEqual(control.read(self.folder).show, "face")
        for text in broken:
            with self.subTest(text=text[:30]):
                self.path.write_text(text, encoding="utf-8")
                with self.assertRaises(control.ControlError):
                    control.read(self.folder)

    def test_to_face_drops_program_card_and_alarm(self) -> None:
        busy = control.Control(show="films", run="menu.service", card="x", alarm="fire", card_until=9.0, news=1.0)
        self.assertEqual(control.to_face(busy, 5.0), control.first(5.0))


if __name__ == "__main__":
    unittest.main()
