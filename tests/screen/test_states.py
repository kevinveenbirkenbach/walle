from __future__ import annotations

import fcntl
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.screen import bench

SCRIPT = bench.REPO / "scripts" / "screen" / "box" / "states.sh"
LIVE = b'{"state": "muted", "since": "2026-01-01T10:00:00Z", "by": "ears"}'
LOCK = "walle-screen-states.lock"
WATCH = """conf=$(sed -n 's/^Environment=WALLE_SCREEN_CONFIG=//p' "$UNITS"/*.d/states.conf)
state=$(sed -n 's/^SCREEN_STATE_FILE=//p' "$conf")
echo "$state $(cat "$state")" >> "$SEEN"
cksum < "$SETTINGS" >> "$SUMS\""""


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
        self.base, self.units, self.tools, self.notes = (self.folder / name for name in ("base", "units", "tools", "notes"))
        for folder in (self.base, self.units, self.tools, self.notes):
            folder.mkdir()
        self.tool("systemctl", 'echo "$*" >> "$CALLS"')
        self.tool("sleep", WATCH)
        self.tool("walle-screen", "echo face")

    def tool(self, name: str, body: str) -> None:
        path = self.tools / name
        path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        path.chmod(0o755)

    def run_states(self, settings: Path) -> int:
        names = {"PATH": f"{self.tools}:{os.environ['PATH']}", "SETTINGS": str(settings), "UNITS": str(self.units)}
        names.update({name.upper(): str(self.notes / name) for name in ("seen", "calls", "sums")})
        command = ["bash", str(SCRIPT), str(settings), "0", str(self.base), str(self.units)]
        return subprocess.run(command, env={**os.environ, **names}, capture_output=True, text=True, timeout=60).returncode

    def lines(self, name: str) -> list[str]:
        path = self.notes / name
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def left(self) -> tuple[list[str], list[str]]:
        return sorted(os.listdir(self.base)), os.listdir(self.units)

    def test_every_state_is_shown_from_a_private_file_below_the_given_folder(self) -> None:
        self.assertEqual(self.run_states(self.settings), 0)
        seen = [line.partition(" ") for line in self.lines("seen")]
        states = [json.loads(text)["state"] for _, _, text in seen]
        self.assertEqual(sorted(set(states)), ["guest", "hot", "idle", "listening", "muted", "speaking", "thinking"])
        self.assertEqual(states[0], "idle")
        self.assertTrue(all(Path(path).parent.parent == self.base for path, _, _ in seen))

    def test_shared_state_of_the_house_is_never_touched(self) -> None:
        before = (self.shared.stat().st_ino, self.shared.stat().st_mtime_ns, sorted(os.listdir(self.shared.parent)))
        self.assertEqual(self.run_states(self.settings), 0)
        after = (self.shared.stat().st_ino, self.shared.stat().st_mtime_ns, sorted(os.listdir(self.shared.parent)))
        self.assertEqual((after, self.shared.read_bytes()), (before, LIVE))

    def test_settings_file_is_the_same_at_every_moment_of_the_run(self) -> None:
        before = (self.settings.read_bytes(), self.settings.stat().st_ino, self.settings.stat().st_mtime_ns)
        self.assertEqual(self.run_states(self.settings), 0)
        self.assertEqual((self.settings.read_bytes(), self.settings.stat().st_ino, self.settings.stat().st_mtime_ns), before)
        self.assertEqual(len(set(self.lines("sums"))), 1)

    def test_kiosk_goes_back_to_its_own_settings_afterwards(self) -> None:
        self.assertEqual(self.run_states(self.settings), 0)
        self.assertEqual(self.lines("calls"), ["daemon-reload", f"restart {self.kiosk}"] * 2)
        self.assertEqual(self.left(), ([LOCK], []))

    def test_run_that_is_stopped_half_way_cleans_up_too(self) -> None:
        self.tool("sleep", WATCH + '\n[ "$(wc -l < "$SEEN")" -lt 3 ] || kill -TERM "$PPID"')
        self.assertNotEqual(self.run_states(self.settings), 0)
        self.assertEqual(self.lines("calls")[-2:], ["daemon-reload", f"restart {self.kiosk}"])
        self.assertEqual(self.left(), ([LOCK], []))

    def test_run_that_was_killed_leaves_nothing_the_next_run_does_not_clear(self) -> None:
        before = self.settings.read_bytes()
        self.tool("sleep", WATCH + '\n[ "$(wc -l < "$SEEN")" -lt 3 ] || kill -KILL "$PPID"')
        self.assertNotEqual(self.run_states(self.settings), 0)
        self.assertEqual(self.settings.read_bytes(), before)
        self.tool("sleep", WATCH)
        self.assertEqual(self.run_states(self.settings), 0)
        self.assertEqual(self.left(), ([LOCK], []))

    def test_second_run_at_the_same_time_is_refused(self) -> None:
        with (self.base / LOCK).open("w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.assertEqual(self.run_states(self.settings), 1)
        self.assertEqual((self.lines("calls"), self.left()), ([], ([LOCK], [])))

    def test_run_is_refused_unless_the_face_is_on(self) -> None:
        for word in ("photos", "films", "off", "unplugged", ""):
            with self.subTest(word=word):
                self.tool("walle-screen", f"echo {word}")
                self.assertEqual(self.run_states(self.settings), 1)
                self.assertEqual((self.lines("calls"), self.left()), ([], ([LOCK], [])))

    def test_settings_that_lack_what_the_run_needs_end_with_an_error_and_change_nothing(self) -> None:
        for key in ("SCREEN_STATE_FILE", "SCREEN_KIOSK_UNIT"):
            with self.subTest(key=key):
                rest = {name: value for name, value in bench.pairs(self.folder).items() if name != key}
                lacking = bench.write(self.folder, rest)
                self.assertEqual(self.run_states(lacking), 1)
                self.assertEqual((self.lines("calls"), self.left()), ([], ([], [])))
        self.assertEqual(self.run_states(self.folder / "nowhere.env"), 1)
