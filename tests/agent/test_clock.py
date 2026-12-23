import os
import unittest

from tests.agent.bench import DAY, BenchCase


class ClockCase(BenchCase):
    def setUp(self):
        super().setUp()
        self.run_program("--apply")
        self.boot = self.root / "boot"

    def pass_days(self, days):
        self.now += days * DAY
        self.uptime_ahead += days * DAY

    def restart(self, days_off, clock_ahead=0):
        """Args:
        days_off: how long the machine is without power.
        clock_ahead: days the clock is wrong afterwards.
        """
        self.now += (days_off + clock_ahead) * DAY
        self.uptime_ahead = 0
        self.write(self.boot, f"boot {self.now}")
        self.constants["BOOT_ID"] = str(self.boot)


class TestClock(ClockCase):
    def test_a_file_with_a_date_in_the_future_stays(self):
        work = self.age(self.write(self.tmp / "folder" / "work"), -400)
        self.assert_kept(work.parent)

    def test_night_after_night_old_entries_go(self):
        for days in (1, 1, 7, 30):
            with self.subTest(days):
                self.write(self.tmp / "old")
                self.pass_days(days)
                self.run_program("--apply")
                self.assertEqual([], os.listdir(self.tmp))

    def test_after_a_restart_old_entries_still_go(self):
        self.write(self.tmp / "old")
        self.restart(days_off=1)
        self.run_program("--apply")
        self.assertEqual([], os.listdir(self.tmp))

    def assert_kept_for_three_days(self):
        self.assertIn("the clock jumped", self.assert_kept(self.work).out)
        for days in (1, 1.5):
            self.pass_days(days)
            self.assertIn("the clock jumped", self.assert_kept(self.work).out)
        self.pass_days(1)
        self.run_program("--apply")
        self.assertFalse(self.work.exists())

    def test_a_clock_that_jumps_ahead_makes_nothing_old(self):
        self.work = self.age(self.write(self.tmp / "work"), 0)
        self.now += 60 * DAY
        self.assert_kept_for_three_days()

    def test_a_clock_that_was_behind_after_a_restart_makes_nothing_old(self):
        self.work = self.age(self.write(self.tmp / "work"), 0)
        self.restart(days_off=10)
        self.assert_kept_for_three_days()

    def test_a_clock_that_goes_back_and_ahead_again_makes_nothing_old(self):
        self.now -= 30 * DAY
        self.work = self.age(self.write(self.tmp / "work"), 0)
        self.assert_kept(self.work)
        self.now += 30 * DAY
        self.assert_kept_for_three_days()

    def test_a_broken_memory_of_the_clock_counts_as_a_jump(self):
        for text in ("", "{}", "[]", '{"boot": 1, "seen": "x", "started": 0, "doubt": null}'):
            with self.subTest(text):
                self.write(self.program / "clock.json", text)
                self.assertIn("the clock jumped", self.assert_kept(self.write(self.tmp / "work")).out)


if __name__ == "__main__":
    unittest.main()
