from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.screen import bench

SCRIPT = bench.REPO / "scripts" / "screen" / "box" / "states.sh"
LIVE = b'{"state": "muted", "since": "2026-01-01T10:00:00Z", "by": "ears"}'
WATCH = 'state=$(sed -n "s/^SCREEN_STATE_FILE=//p" "$SETTINGS")\necho "$state $(cat "$state" 2>/dev/null)" >> "$SEEN"'


class States(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.settings = bench.write(self.folder, bench.pairs(self.folder))
        self.shared = Path(bench.pairs(self.folder)["SCREEN_STATE_FILE"])
        self.kiosk = bench.pairs(self.folder)["SCREEN_KIOSK_UNIT"]
        self.shared.parent.mkdir(parents=True, exist_ok=True)
        self.shared.write_bytes(LIVE)
        self.base = self.folder / "base"
        self.base.mkdir()
        self.tools = self.folder / "tools"
        self.tools.mkdir()
        self.notes = self.folder / "notes"
        self.notes.mkdir()
        self.tool("systemctl", 'echo "$*" >> "$CALLS"')
        self.tool("sleep", WATCH)

    def tool(self, name: str, body: str) -> None:
        path = self.tools / name
        path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        path.chmod(0o755)

    def run_states(self, settings: Path) -> int:
        names = {"PATH": f"{self.tools}:{os.environ['PATH']}", "SETTINGS": str(settings), "SEEN": str(self.notes / "seen"), "CALLS": str(self.notes / "calls")}
        done = subprocess.run(["bash", str(SCRIPT), str(settings), "0", str(self.base)], env={**os.environ, **names}, capture_output=True, text=True, timeout=60)
        return done.returncode

    def lines(self, name: str) -> list[str]:
        path = self.notes / name
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def test_every_state_is_shown_from_a_private_file_below_the_given_folder(self) -> None:
        self.assertEqual(self.run_states(self.settings), 0)
        seen = [line.partition(" ") for line in self.lines("seen")]
        states = [json.loads(text)["state"] for _, _, text in seen if text]
        self.assertEqual(sorted(set(states)), ["guest", "hot", "idle", "listening", "muted", "speaking", "thinking"])
        self.assertTrue(all(Path(path).parent.parent == self.base for path, _, _ in seen))

    def test_shared_state_of_the_house_is_never_touched(self) -> None:
        before = (self.shared.stat().st_ino, self.shared.stat().st_mtime_ns, sorted(os.listdir(self.shared.parent)))
        self.assertEqual(self.run_states(self.settings), 0)
        after = (self.shared.stat().st_ino, self.shared.stat().st_mtime_ns, sorted(os.listdir(self.shared.parent)))
        self.assertEqual((after, self.shared.read_bytes()), (before, LIVE))

    def test_settings_are_put_back_and_the_kiosk_starts_again_with_them(self) -> None:
        before = self.settings.read_bytes()
        self.assertEqual(self.run_states(self.settings), 0)
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertEqual(self.lines("calls"), [f"restart {self.kiosk}"] * 2)
        self.assertEqual(os.listdir(self.base), [])

    def test_run_that_is_stopped_half_way_puts_the_settings_back_too(self) -> None:
        before = self.settings.read_bytes()
        self.tool("sleep", WATCH + '\n[ "$(wc -l < "$SEEN")" -lt 3 ] || kill -TERM "$PPID"')
        self.assertNotEqual(self.run_states(self.settings), 0)
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertEqual(self.lines("calls")[-1], f"restart {self.kiosk}")
        self.assertLess(len(self.lines("seen")), 8)

    def test_settings_that_lack_what_the_run_needs_end_with_an_error_and_change_nothing(self) -> None:
        for key in ("SCREEN_STATE_FILE", "SCREEN_KIOSK_UNIT"):
            with self.subTest(key=key):
                rest = {name: value for name, value in bench.pairs(self.folder).items() if name != key}
                lacking = bench.write(self.folder, rest)
                before = lacking.read_bytes()
                self.assertEqual(self.run_states(lacking), 1)
                self.assertEqual((lacking.read_bytes(), self.lines("calls"), os.listdir(self.base)), (before, [], []))
        self.assertEqual(self.run_states(self.folder / "nowhere.env"), 1)
