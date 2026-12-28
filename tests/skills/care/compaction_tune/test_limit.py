import verdict

from ._support import Bench


class LimitTest(Bench):
    def lower(self):
        self.rounds(3, 100000, 90)
        self.main("run")
        self.assertEqual(self.value, 250000)

    def test_a_limit_that_a_new_container_lost_comes_back(self):
        self.lower()
        for lost in (None, 300000):
            self.start_container()
            self.value = lost
            self.assertIn("250000", self.main("run"))
            self.assertEqual(self.value, 250000)
        self.assertEqual(self.main("run"), "")

    def test_the_first_check_sets_the_limit_of_the_template(self):
        self.value = None
        self.main("run")
        self.assertEqual(self.value, 300000)

    def test_a_limit_set_by_hand_is_the_new_base(self):
        self.lower()
        self.value = 300000
        self.assertEqual((self.main("run"), self.value), ("", 300000))
        self.rounds(3, 100000, 5)
        self.assertEqual((self.why(), self.value), (verdict.OFTEN, 350000))

    def test_a_limit_beyond_the_bounds_stays_and_is_told_once(self):
        self.value = 500000
        self.rounds(3, 100000, 5)
        self.assertIn("500000", self.main("run"))
        self.assertEqual((self.main("run"), self.value), ("", 500000))

    def test_a_limit_that_hermes_does_not_take_is_an_error_and_no_second_step(self):
        self.rounds(3, 100000, 5)
        self.is_deaf = True
        with self.assertRaises(SystemExit):
            self.main("run")
        self.is_deaf = False
        self.assertEqual((self.why(), self.value), (verdict.FEW, 300000))

    def test_a_look_changes_nothing(self):
        self.rounds(3, 100000, 5)
        self.assertIn(verdict.OFTEN, self.main("show"))
        self.assertEqual((self.value, self.state.exists()), (300000, False))
