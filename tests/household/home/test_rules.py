import unittest

from scripts.household.home.walle_home import rules
from scripts.household.home.walle_home.rules import DAY, MINUTE, Fact, Watch

NOW = 100 * DAY


def fact(kind: str, age: float) -> Fact:
    return Fact(kind, "zha:1", "sensor", NOW - age, False)


class WhatIsTold(unittest.TestCase):
    def test_an_open_fridge_is_told_after_three_minutes(self) -> None:
        watch = Watch()
        self.assertEqual(watch.due([fact("fridge", 2 * MINUTE)], NOW, False)[0], [])
        self.assertEqual(len(watch.due([fact("fridge", 3 * MINUTE)], NOW, False)[0]), 1)

    def test_a_fridge_is_told_at_night_too(self) -> None:
        self.assertTrue(Watch().due([fact("fridge", 5 * MINUTE)], NOW, True)[1])

    def test_a_sensor_is_told_after_a_silent_day(self) -> None:
        watch = Watch()
        self.assertEqual(watch.due([fact("silent", DAY - 1)], NOW, False)[0], [])
        self.assertEqual(len(watch.due([fact("silent", DAY)], NOW, False)[0]), 1)

    def test_a_low_battery_waits_for_the_morning(self) -> None:
        watch, low = Watch(), [fact("battery", 0)]
        self.assertEqual(watch.due(low, NOW, True)[0], [])
        self.assertEqual(len(watch.due(low, NOW + 1, False)[0]), 1)

    def test_a_lost_detector_or_siren_is_told_at_night_and_heard_in_the_morning(
        self,
    ) -> None:
        for kind in ("deaf", "no siren", "dead siren"):
            with self.subTest(kind):
                watch, lost = Watch(), [fact(kind, 10 * MINUTE)]
                self.assertEqual(watch.due(lost, NOW - 1, True), ([], False))
                texts, noise = watch.due(lost, NOW, True)
                self.assertEqual((len(texts), noise), (1, False))
                self.assertEqual(watch.due(lost, NOW + MINUTE, True), ([], False))
                self.assertEqual(watch.due(lost, NOW + 2 * MINUTE, False), ([], True))
                self.assertEqual(watch.due(lost, NOW + 3 * MINUTE, False), ([], False))

    def test_a_detector_that_came_back_at_night_makes_no_noise(self) -> None:
        watch = Watch()
        watch.due([fact("deaf", 10 * MINUTE)], NOW, True)
        self.assertEqual(watch.due([], NOW + MINUTE, False), ([], False))

    def test_nothing_is_told_every_minute(self) -> None:
        watch, wrong = Watch(), [fact("fridge", 5 * MINUTE)]
        watch.due(wrong, NOW, False)
        self.assertEqual(watch.due(wrong, NOW + MINUTE, False)[0], [])
        self.assertEqual(len(watch.due(wrong, NOW + 30 * MINUTE, False)[0]), 1)

    def test_a_thing_that_ended_and_came_back_is_told_again(self) -> None:
        watch, wrong = Watch(), [fact("fridge", 5 * MINUTE)]
        watch.due(wrong, NOW, False)
        watch.due([], NOW + MINUTE, False)
        self.assertEqual(len(watch.due(wrong, NOW + 2 * MINUTE, False)[0]), 1)

    def test_every_kind_can_be_told(self) -> None:
        for kind in rules.WAITS:
            with self.subTest(kind):
                self.assertEqual(
                    len(Watch().due([fact(kind, 9 * DAY)], NOW, False)[0]), 1
                )


class HowThingsAreRead(unittest.TestCase):
    def test_quiet_hours_reach_over_midnight(self) -> None:
        night = ("22:00", "07:00")
        self.assertTrue(rules.quiet_now("23:30", night))
        self.assertTrue(rules.quiet_now("06:59", night))
        self.assertFalse(rules.quiet_now("07:00", night))
        self.assertTrue(rules.quiet_now("13:00", ("12:00", "14:00")))
        self.assertFalse(rules.quiet_now("12:00", ("00:00", "00:00")))

    def test_a_battery_that_says_nothing_is_not_low(self) -> None:
        self.assertTrue(rules.battery_low("15", False))
        self.assertFalse(rules.battery_low("16.5", False))
        self.assertFalse(rules.battery_low("unavailable", False))
        self.assertTrue(rules.battery_low("on", True))
        self.assertFalse(rules.battery_low("off", True))
