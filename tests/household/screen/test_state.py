from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from scripts.household.screen import state
from tests.household.screen import _bench as bench

IDLE = {"state": "idle", "since": "", "by": ""}


class StateReader(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.box = bench.box(Path(scratch.name), {})

    def read(self) -> dict[str, str]:
        return state.read(self.box.state_file)

    def test_missing_file_means_idle(self) -> None:
        self.assertEqual(self.read(), IDLE)

    def test_every_known_state_is_read(self) -> None:
        for name in state.STATES:
            with self.subTest(state=name):
                bench.state(self.box, {"state": name, "since": "2026-01-01T10:00:00Z", "by": "ears"})
                self.assertEqual(self.read(), {"state": name, "since": "2026-01-01T10:00:00Z", "by": "ears"})

    def test_broken_file_means_idle(self) -> None:
        for broken in ("", "{", '{"state": "listening"', "\x00\x01", "listening"):
            with self.subTest(text=broken):
                self.box.state_file.write_text(broken, encoding="utf-8")
                self.assertEqual(self.read(), IDLE)

    def test_file_that_is_no_text_means_idle(self) -> None:
        self.box.state_file.write_bytes(b"\xff\xfe\x00{")
        self.assertEqual(self.read(), IDLE)

    def test_wrong_shape_means_idle(self) -> None:
        for data in ([], ["listening"], "listening", 7, None, {}, {"since": "now"}):
            with self.subTest(data=data):
                bench.state(self.box, data)
                self.assertEqual(self.read(), IDLE)

    def test_unknown_state_means_idle(self) -> None:
        for name in ("sleeping", "LISTENING", "", 3, None, ["idle"], {"idle": 1}):
            with self.subTest(state=name):
                bench.state(self.box, {"state": name, "since": "2026-01-01T10:00:00Z", "by": "ears"})
                self.assertEqual(self.read(), IDLE)

    def test_missing_since_and_by_keep_the_state(self) -> None:
        bench.state(self.box, {"state": "muted"})
        self.assertEqual(self.read(), {"state": "muted", "since": "", "by": ""})

    def test_odd_since_and_by_never_break_the_read(self) -> None:
        bench.state(self.box, {"state": "hot", "since": 1766400000, "by": ["fan"]})
        self.assertEqual(self.read(), {"state": "hot", "since": "1766400000", "by": ""})

    def test_folder_in_place_of_the_file_means_idle(self) -> None:
        self.box.state_file.mkdir()
        self.assertEqual(self.read(), IDLE)

    def test_deeply_nested_or_huge_file_means_idle(self) -> None:
        for text in ("[" * 200000, json.dumps({"state": "hot", "since": "x" * (state.LIMIT + 1)})):
            with self.subTest(size=len(text)):
                self.box.state_file.write_text(text, encoding="utf-8")
                self.assertEqual(self.read(), IDLE)

    def test_link_or_pipe_in_place_of_the_file_means_idle(self) -> None:
        elsewhere = self.box.state_file.with_name("elsewhere.json")
        elsewhere.write_text(json.dumps({"state": "hot", "since": "", "by": ""}), encoding="utf-8")
        self.box.state_file.symlink_to(elsewhere)
        self.assertEqual(self.read(), IDLE)
        self.box.state_file.unlink()
        os.mkfifo(self.box.state_file)
        self.assertEqual(self.read(), IDLE)

    def test_reader_never_writes_the_file(self) -> None:
        bench.state(self.box, {"state": "guest", "since": "x", "by": "door"})
        before = (self.box.state_file.read_bytes(), self.box.state_file.stat().st_mtime_ns)
        self.read()
        self.assertEqual((self.box.state_file.read_bytes(), self.box.state_file.stat().st_mtime_ns), before)


if __name__ == "__main__":
    unittest.main()
