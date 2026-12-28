import verdict

from ._support import DAY, Bench


class VerdictTest(Bench):
    def test_too_few_cases_decide_nothing(self):
        self.rounds(2, 100000, 5)
        self.assertEqual((self.main("run"), self.value), ("", 300000))
        self.assertEqual(self.last_row()["why"], verdict.FEW)

    def test_too_often_goes_one_step_up_and_says_so(self):
        self.rounds(3, 100000, 5)
        self.assertIn("350000", self.main("run"))
        self.assertEqual((self.value, self.last_row()["why"]), (350000, verdict.OFTEN))
        self.assertEqual((self.main("run"), self.value), ("", 350000))

    def test_too_full_after_a_compaction_goes_up(self):
        self.rounds(3, 200000, 30)
        self.assertEqual((self.why(), self.value), (verdict.OFTEN, 350000))

    def test_room_to_spare_goes_one_step_down(self):
        self.rounds(3, 100000, 90)
        self.assertEqual((self.why(), self.value), (verdict.ROOM, 250000))

    def test_no_step_down_to_a_limit_that_would_be_too_full(self):
        self.rounds(3, 160000, 90)
        self.assertEqual((self.why(), self.value), (verdict.FITS, 300000))

    def test_a_limit_that_fits_stays(self):
        self.rounds(3, 100000, 30)
        self.assertEqual((self.main("run"), self.value), ("", 300000))
        self.assertEqual(self.last_row()["why"], verdict.FITS)

    def test_the_bounds_hold(self):
        self.value = 400000
        self.rounds(3, 100000, 5)
        self.assertEqual((self.why(), self.value), (verdict.TOP, 400000))
        self.value = 200000
        self.rounds(3, 100000, 90)
        self.assertEqual((self.why(), self.value), (verdict.BOTTOM, 200000))

    def test_the_limit_does_not_swing_between_two_values(self):
        self.value = 250000
        self.rounds(3, 100000, 5)
        self.assertEqual((self.why(), self.value), (verdict.OFTEN, 300000))
        self.rounds(3, 100000, 90)
        self.assertEqual((self.why(), self.value), (verdict.SWING, 300000))
        self.now += 31 * DAY
        self.assertEqual((self.why(), self.value), (verdict.ROOM, 250000))

    def test_compactions_that_the_limit_did_not_cause_do_not_count(self):
        for trigger, limit in (("gateway_hygiene", 300000), ("post_tool", 231200)):
            for _ in range(4):
                self.compact(trigger, limit)
                self.call(100000, 2.0)
                self.call(100000, 2.0)
        self.assertEqual((self.why(), self.value), (verdict.FEW, 300000))
