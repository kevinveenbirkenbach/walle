import unittest
import unittest.mock

from tests.skills.protected.repository import _servers as invented
from tests.skills.protected.repository._bench import TwoServers, check_copies


class NewsTest(TwoServers):
    def told(self, *more):
        status, shown = self.run_check("--news", *more)
        self.assertEqual(status, 0)
        return shown

    def test_nothing_new_says_nothing(self):
        self.assertEqual(self.told(), "")

    def test_a_red_one_is_told_once_and_again_after_a_week(self):
        self.gone(self.copy)
        told = []
        for _day in range(9):
            told.append("robot/lamp" in self.told())
            self.later(24)
        self.assertEqual(told, [True, *[False] * 6, True, False])

    def test_a_second_red_one_is_told_at_once(self):
        self.gone(self.copy)
        self.told()
        invented.make(self.away, "robot/fork")
        self.assertIn("robot/fork", self.told())

    def test_the_end_of_all_trouble_is_told_once(self):
        self.gone(self.copy)
        self.told()
        self.mirror()
        self.assertIn("in order", self.told())
        self.assertEqual(self.told(), "")

    def test_a_silent_server_does_not_end_the_trouble(self):
        self.gone(self.copy)
        self.told()
        self.home.instead = (503, b"")
        self.assertEqual(self.told(), "")
        self.home.instead = None
        self.assertEqual(self.told(), "")

    def test_a_leak_goes_on_while_the_list_does_not_come_and_is_not_told_again_after_it(self):
        silent = unittest.mock.patch.object(check_copies.servers, "listed", side_effect=check_copies.servers.Silent)
        private = self.root / "settings"
        private.mkdir()
        invented.git(private, "init", "--quiet", "--bare", "--initial-branch=main")
        invented.commit(private, "only here")
        invented.commit(self.lamp, "only here")
        self.mirror()
        self.assertIn("private settings", self.told("--private", str(private)))
        with silent:
            for _day in range(3):
                self.assertNotIn("in order", self.told("--private", str(private)))
                self.later(24)
        self.assertNotIn("robot/lamp", self.told("--private", str(private)))

    def test_trouble_goes_on_until_the_copy_is_full_and_is_told_once(self):
        self.gone(self.copy)
        self.told()
        self.copy.mkdir()
        invented.git(self.copy, "init", "--quiet", "--bare", "--initial-branch=main")
        self.assertEqual(self.told(), "")
        self.gone(self.copy)
        self.assertEqual(self.told(), "")
        self.mirror()
        self.assertIn("in order", self.told())

    def test_all_is_well_only_when_every_copy_is(self):
        self.gone(self.copy)
        self.told()
        invented.mirror(self.lamp, self.copy)
        invented.commit(self.house, "second")
        self.assertEqual(self.told(), "")
        self.mirror()
        self.assertIn("in order", self.told())

    def test_a_look_without_the_private_folder_does_not_end_a_leak(self):
        private = self.root / "settings"
        invented.mirror(self.lamp, private)
        self.assertIn("private settings", self.told("--private", str(private)))
        self.assertEqual(self.told(), "")

    def test_a_daily_look_that_starts_a_little_earlier_still_tells_it_after_a_week(self):
        self.gone(self.copy)
        self.told()
        self.later(7 * 24 - 0.1)
        self.assertIn("robot/lamp", self.told())

    def test_a_copy_that_is_only_behind_is_no_news(self):
        self.told()
        invented.commit(self.lamp, "second")
        self.assertEqual(self.told(), "")


if __name__ == "__main__":
    unittest.main()
