import json
import os
import subprocess
import threading
import time
import unittest
from unittest.mock import patch

import board as boards
import checks
import pi_slot

from ._support import NOW, PROOF, QueueCase


class SlotTest(QueueCase):
    def setUp(self):
        super().setUp()
        for name, value in (("free_memory", 4000), ("heavy_work", [])):
            patcher = patch.object(pi_slot, name, return_value=value)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        patcher = patch.object(pi_slot.subprocess, "Popen")
        self.popen = patcher.start()
        self.addCleanup(patcher.stop)

    def result(self, name, **more):
        (self.home / "runs").mkdir(exist_ok=True)
        path = self.home / "runs" / f"{name}.json"
        path.write_text(json.dumps({"run": self.board["jobs"][name]["run"], **more}), encoding="utf-8")

    def test_the_next_film_starts_when_one_is_done(self):
        first, second = self.job("a"), self.job("b")
        pi_slot.step(self.board, self.home, NOW)
        self.assertEqual((first["state"], second["state"]), ("running", "ready"))
        self.result("a", proof=PROOF)
        pi_slot.step(self.board, self.home, NOW + 60)
        self.assertEqual((first["state"], second["state"]), ("verified", "running"))
        self.assertEqual(self.popen.call_count, 2)

    def test_nothing_starts_beside_a_living_render(self):
        job = self.job("a")
        with pi_slot.claim(self.home):
            pi_slot.step(self.board, self.home, NOW)
        self.assertEqual(job["state"], "ready")

    def test_a_slow_render_is_told_once(self):
        self.job("a", state="running", run=str(NOW), minutes=10)
        with pi_slot.claim(self.home):
            for minutes in (29, 31, 40):
                pi_slot.step(self.board, self.home, NOW + minutes * 60)
        self.assertEqual(len(self.board["lines"]), 1)

    def test_nothing_starts_without_memory_or_beside_heavy_work(self):
        job = self.job("a")
        self.free_memory.return_value = 1999
        pi_slot.step(self.board, self.home, NOW)
        self.free_memory.return_value, self.heavy_work.return_value = 4000, ["ffmpeg"]
        pi_slot.step(self.board, self.home, NOW)
        self.assertEqual(job["state"], "ready")

    def test_a_killed_render_starts_three_times_and_then_gives_way(self):
        job, other = self.job("a"), self.job("b")
        for minute in range(4):
            pi_slot.step(self.board, self.home, NOW + minute)
        self.assertEqual((job["state"], other["state"]), ("failed", "running"))
        self.assertEqual(len(self.board["lines"]), 1)

    def test_the_result_of_an_older_run_does_not_count(self):
        job = self.job("a")
        pi_slot.step(self.board, self.home, NOW)
        self.result("a", proof=PROOF, run="0")
        pi_slot.step(self.board, self.home, NOW + 1)
        self.assertEqual((job["state"], job["proof"]), ("running", {}))


class HeavyWorkTest(QueueCase):
    def setUp(self):
        super().setUp()
        self.processes = self.home / "proc"
        self.processes.mkdir()
        patcher = patch.object(pi_slot, "Path", return_value=self.processes)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_as_piper(self, target):
        link = self.home / f"{len(list(self.home.iterdir()))}" / "piper"
        link.parent.mkdir()
        target(link)
        process = subprocess.Popen(["cat", str(link)], stdout=subprocess.DEVNULL)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        entry = self.processes / str(process.pid)
        entry.symlink_to(f"/proc/{process.pid}")
        self.until(lambda: b"piper" in (entry / "cmdline").read_bytes())
        return entry

    def until(self, is_so):
        end, pause = time.monotonic() + 30, threading.Event()
        while not is_so():
            self.assertLess(time.monotonic(), end, "the process does not get so far")
            pause.wait(0.01)

    def until_it_worked(self, entry):
        """Args:
            entry: a process.

        Returns:
            A stand-in for sleep. It ends when the process has used as much time as one processor gives in that
            while, however many other programs share it.
        """
        def wait(seconds):
            before = pi_slot.used_time(entry)
            self.until(lambda: pi_slot.used_time(entry) - before >= seconds * os.sysconf("SC_CLK_TCK"))

        return wait

    def test_a_voice_service_that_waits_is_no_heavy_work(self):
        self.run_as_piper(os.mkfifo)
        self.assertEqual(pi_slot.heavy_work(), [])
        busy = self.run_as_piper(lambda link: link.symlink_to("/dev/zero"))
        with patch.object(pi_slot.time, "sleep", self.until_it_worked(busy)):
            self.assertEqual(pi_slot.heavy_work(), ["piper"])


class WorkTest(QueueCase):
    def work(self, command, **found):
        with boards.opened(self.home) as board:
            boards.add(board, "a", {"output": "a.mp4", "command": command})
        (self.home / "runs").mkdir()
        lock = os.open(self.home / "x", os.O_CREAT | os.O_RDWR)
        with patch.object(checks, "film", **found):
            pi_slot.work(self.home, "a", "1", lock)
        return json.loads((self.home / "runs/a.json").read_text(encoding="utf-8"))

    def test_a_good_film_leaves_its_proof(self):
        self.assertEqual(self.work(["true"], return_value=PROOF), {"run": "1", "proof": PROOF})

    def test_a_failed_program_leaves_an_error(self):
        self.assertIn("error", self.work(["false"], return_value=PROOF))

    def test_a_broken_film_leaves_an_error(self):
        self.assertEqual(self.work([], side_effect=checks.Bad("short")), {"run": "1", "error": "short"})


if __name__ == "__main__":
    unittest.main()
