import unittest
from datetime import UTC, datetime
from types import SimpleNamespace

from scripts.household.home.walle_home import rules
from scripts.household.home.walle_home.rules import DAY, MINUTE, Fact, Sockets, Watch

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


class WhatMustStayOn(unittest.TestCase):
    def setUp(self) -> None:
        self.states: dict[str, SimpleNamespace] = {}
        self.watch = Watch()
        self.sockets = Sockets(self.states, self.watch)
        self.units = [SimpleNamespace(key="freezer", switch="switch.freezer")]
        self.show("on", 0)

    def show(self, state: str, minute: float, **values: object) -> None:
        changed = datetime.fromtimestamp(NOW + minute * MINUTE, UTC)
        self.states["switch.freezer"] = SimpleNamespace(
            state=state, last_changed=changed, attributes=values
        )

    def told(self, minute: float, quiet: bool = False) -> tuple[list[str], bool]:
        now, wanted = NOW + minute * MINUTE, {"freezer": "freezer (cellar)"}
        facts = self.sockets.kept_on(wanted, self.units, set(), now)
        due, noise = self.watch.due(facts, now, quiet)
        return [fact.kind for fact in due], noise

    def test_a_socket_that_is_on_is_no_news(self) -> None:
        for minute in range(20):
            self.assertEqual(self.told(minute), ([], False))

    def test_a_socket_that_is_off_or_away_is_told_once_and_once_when_it_is_over(
        self,
    ) -> None:
        for number, state in enumerate(("off", "unavailable", "unknown")):
            with self.subTest(state):
                begin = number * 10_000
                self.show(state, begin)
                self.assertEqual(self.told(begin), ([], False))
                self.assertEqual(self.told(begin + 4), ([], False))
                self.assertEqual(self.told(begin + 5), ([rules.DARK], True))
                for minute in (6, 60, 9_000):
                    self.assertEqual(self.told(begin + minute), ([], False))
                self.show("on", begin + 9_001)
                self.assertEqual(self.told(begin + 9_005), ([], False))
                self.assertEqual(self.told(begin + 9_006), ([rules.BACK], False))
                self.assertEqual(self.told(begin + 9_007), ([], False))

    def test_a_short_break_is_no_news(self) -> None:
        self.show("off", 0)
        self.assertEqual(self.told(4), ([], False))
        self.show("on", 4)
        for minute in (5, 6, 60):
            self.assertEqual(self.told(minute), ([], False))

    def test_it_is_told_at_night_and_heard_in_the_morning(self) -> None:
        self.show("off", 0)
        self.told(0, quiet=True)
        self.assertEqual(self.told(5, quiet=True), ([rules.DARK], False))
        self.assertEqual(self.told(6), ([], True))
        self.show("on", 7)
        self.assertEqual(self.told(12, quiet=True), ([rules.BACK], False))

    def test_a_socket_that_comes_and_goes_brings_no_flood(self) -> None:
        kinds = []
        for minute in range(600):
            self.show("on" if minute % 4 == 3 else "off", minute)
            kinds += self.told(minute)[0]
        self.assertEqual(kinds, [rules.DARK])

    def test_a_socket_that_is_off_and_then_away_is_not_waited_for_again(self) -> None:
        self.show("off", 0)
        self.told(1)
        self.show("unavailable", 4)
        self.assertEqual(self.told(6)[0], [rules.DARK])

    def test_a_socket_that_nobody_knows_any_more_is_told(self) -> None:
        self.units.clear()
        self.assertEqual(self.told(0), ([], False))
        self.assertEqual(self.told(5)[0], [rules.DARK])

    def test_a_socket_that_cannot_report_does_not_count_as_on(self) -> None:
        self.show("on", 0, assumed_state=True)
        self.told(0)
        self.assertEqual(self.told(5)[0], [rules.DARK])

    def test_a_clock_that_was_set_makes_nobody_wait_less(self) -> None:
        self.show("off", 0)
        self.told(1)
        for times in self.sockets.times():
            times.update({key: at + 600 * MINUTE for key, at in times.items()})
        self.assertEqual(self.told(605), ([], False))
        self.assertEqual(self.told(606)[0], [rules.DARK])

    def test_a_clock_that_was_set_ends_no_warning_early(self) -> None:
        self.show("off", 0)
        self.told(0)
        self.assertEqual(self.told(5)[0], [rules.DARK])
        self.show("on", 6)
        self.sockets.changed("switch.freezer", "off", NOW + 6 * MINUTE)
        for times in self.sockets.times():
            times.update({key: at + 600 * MINUTE for key, at in times.items()})
        self.assertEqual(self.told(607)[0], [])
        self.assertEqual(self.told(611)[0], [rules.BACK])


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
