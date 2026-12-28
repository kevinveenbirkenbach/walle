import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import idle_unload

NOW = 1_800_000_000
TICKS = os.sysconf("SC_CLK_TCK")
LISTED = "NAME ID SIZE PROCESSOR UNTIL\nsmall:1b abc 1GB CPU Forever\n"


class UnloadTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.home, self.proc = self.top / "home", self.top / "proc"
        self.home.mkdir()
        self.proc.mkdir()
        (self.proc / "meminfo").write_text("MemTotal: 8192000 kB\nMemAvailable: 2048000 kB\n")
        (self.top / "temp").write_text("80400\n")
        self.said, self.stopped, self.meanwhile = LISTED, [], lambda: None
        for name, value in (("PROC", self.proc), ("SENSOR", self.top / "temp")):
            self.swap(patch.object(idle_unload, name, value))
        self.swap(patch.object(idle_unload.subprocess, "run", self.ollama))
        self.swap(patch.object(idle_unload.time, "sleep", lambda seconds: self.meanwhile()))

    def swap(self, patched):
        patched.start()
        self.addCleanup(patched.stop)

    def ollama(self, command, **options):
        if self.said is None:
            raise subprocess.TimeoutExpired(command, options["timeout"])
        if command[-2] == "stop":
            self.stopped.append(command[-1])
        return subprocess.CompletedProcess(command, 0, self.said, "")

    def server(self, number, seconds, started):
        folder = self.proc / str(number)
        folder.mkdir(exist_ok=True)
        (folder / "cmdline").write_bytes(b"/usr/lib/ollama/llama-server\0--model\0x\0")
        fields = ["S", *["0"] * 10, str(int(seconds * TICKS)), "0", *["0"] * 6, str(started)]
        (folder / "stat").write_text(f"{number} (llama (server)) {' '.join(fields)} 0\n")

    def look(self, now):
        return idle_unload.look(self.home, now)

    def rows(self):
        return [json.loads(line) for line in (self.home / "track.jsonl").read_text().splitlines()]

    def test_a_model_that_did_nothing_is_unloaded_at_the_second_look(self):
        self.server(7, 50, 1)
        self.assertTrue(self.look(NOW))
        self.assertEqual(self.stopped, [])
        self.assertTrue(self.look(NOW + 300))
        self.assertEqual(self.stopped, ["small:1b"])
        first, second = self.rows()
        self.assertEqual((first["temp"], first["free_mb"], first["unloaded"]), (80.4, 2000, []))
        self.assertEqual((second["models"], second["unloaded"]), (["small:1b"], ["small:1b"]))

    def test_a_model_that_worked_stays(self):
        self.server(7, 50, 1)
        self.look(NOW)
        self.server(7, 90, 1)
        self.look(NOW + 300)
        self.assertEqual(self.stopped, [])

    def test_a_request_that_starts_just_now_keeps_the_model(self):
        self.server(7, 50, 1)
        self.look(NOW)
        self.meanwhile = lambda: self.server(7, 53, 1)
        self.look(NOW + 300)
        self.assertEqual(self.stopped, [])

    def test_one_working_server_keeps_all_models(self):
        self.server(7, 50, 1)
        self.server(8, 50, 1)
        self.look(NOW)
        self.server(8, 90, 1)
        self.look(NOW + 300)
        self.assertEqual(self.stopped, [])

    def test_a_new_server_under_an_old_number_is_not_known_yet(self):
        self.server(7, 50, 1)
        self.look(NOW)
        self.server(7, 50, 2)
        self.look(NOW + 300)
        self.assertEqual(self.stopped, [])

    def test_looks_too_close_or_too_far_apart_decide_nothing(self):
        for passed in (idle_unload.SHORTEST - 1, idle_unload.LONGEST + 1):
            with self.subTest(passed=passed):
                self.server(7, 50, 1)
                self.look(NOW)
                self.look(NOW + passed)
                self.assertEqual(self.stopped, [])

    def test_ollama_without_an_answer_fails_and_still_leaves_a_row(self):
        self.said = None
        self.assertFalse(self.look(NOW))
        self.assertIsNone(self.rows()[0]["models"])

    def test_a_damaged_state_and_a_silent_sensor_do_not_end_the_look(self):
        (self.home / "state.json").write_text("{")
        (self.top / "temp").unlink()
        self.server(7, 50, 1)
        self.assertTrue(self.look(NOW))
        self.assertIsNone(self.rows()[0]["temp"])

    def test_the_track_stays_bounded(self):
        with patch.object(idle_unload, "KEEP_ROWS", 3):
            for number in range(5):
                self.look(NOW + number)
        self.assertEqual([row["at"] for row in self.rows()], [NOW + 2, NOW + 3, NOW + 4])
