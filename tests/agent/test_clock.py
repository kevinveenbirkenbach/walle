import os
import unittest

from tests.agent._bench import DAY, HELPERS, NAMESPACE, BenchCase

DOUBT = "this machine started or its clock jumped"


class ClockCase(BenchCase):
    def setUp(self):
        super().setUp()
        self.steady_clock = False
        self.boot = self.root / "boot"

    def pass_days(self, days):
        self.now += days * DAY
        self.uptime_ahead += days * DAY

    def run_long_enough(self):
        self.run_program("--apply")
        self.pass_days(3)
        self.run_program("--apply")

    def restart(self, days_off):
        self.now += days_off * DAY
        self.uptime_ahead = 0
        self.write(self.boot, f"boot {self.now}")
        self.constants["BOOT_ID"] = str(self.boot)

    def assert_kept_for_three_days(self):
        self.assertIn(DOUBT, self.assert_kept(self.work).out)
        for days in (1, 1.5):
            self.pass_days(days)
            self.assertIn(DOUBT, self.assert_kept(self.work).out)
        self.pass_days(1)
        self.run_program("--apply")
        self.assertFalse(self.work.exists())


class TestClock(ClockCase):
    def test_a_file_with_a_date_in_the_future_stays(self):
        self.run_long_enough()
        work = self.age(self.work_in(self.tmp / "folder" / "work"), -400)
        self.assert_kept(work.parent)

    def test_night_after_night_old_entries_go(self):
        self.run_long_enough()
        for days in (1, 1, 7, 30):
            with self.subTest(days):
                self.work_in(self.tmp / "old")
                self.pass_days(days)
                self.run_program("--apply")
                self.assertEqual([], os.listdir(self.tmp))

    def test_the_first_run_trusts_no_age(self):
        self.work = self.work_in(self.tmp / "work")
        self.assert_kept_for_three_days()

    def test_after_a_restart_no_age_is_sure(self):
        for days_off in (0, 1, 10):
            with self.subTest(days_off):
                self.fresh_bench()
                self.run_long_enough()
                self.work = self.work_in(self.tmp / "work")
                self.restart(days_off)
                self.assert_kept_for_three_days()

    @unittest.skipUnless(NAMESPACE, "needs the right to mount a small disk")
    def test_a_full_disk_does_not_make_a_restart_last_for_ever(self):
        self.run_long_enough()
        self.work_in(self.tmp / "work")
        self.restart(0)
        found = []
        for night, days in enumerate((0, 1, 1.5, 1)):
            self.pass_days(days)
            after = str(self.root / f"after{night}")
            self.in_namespace(str(HELPERS / "small_disk.sh"), str(self.program), after, "0", "0")
            found.append(self.run_program("--apply").line("work").split()[0])
        self.assertEqual(["keep", "keep", "keep", "DELETED"], found)

    def test_a_clock_that_jumps_ahead_makes_nothing_old(self):
        self.run_long_enough()
        self.work = self.age(self.work_in(self.tmp / "work"), 0)
        self.now += 60 * DAY
        self.assert_kept_for_three_days()

    def test_a_clock_that_is_set_a_little_is_trusted(self):
        for hours, words in ((0.5, "DELETED"), (2, DOUBT)):
            with self.subTest(hours):
                self.fresh_bench()
                self.run_long_enough()
                self.work_in(self.tmp / "work")
                self.pass_days(5)
                self.now += hours * 3600
                self.assertIn(words, self.run_program("--apply").line("work"))

    def test_a_clock_that_goes_back_and_ahead_again_makes_nothing_old(self):
        self.run_long_enough()
        self.now -= 30 * DAY
        self.work = self.age(self.work_in(self.tmp / "work"), 0)
        self.assert_kept(self.work)
        self.now += 30 * DAY
        self.assert_kept_for_three_days()

    def test_a_broken_memory_of_the_clock_counts_as_a_jump(self):
        self.run_long_enough()
        for text in ("", "{}", "[]", '{"boot": 1, "started": "x", "doubt": null}'):
            with self.subTest(text):
                self.write(self.clock_memory, text)
                self.assertIn(DOUBT, self.assert_kept(self.work_in(self.tmp / "work")).out)


if __name__ == "__main__":
    unittest.main()
