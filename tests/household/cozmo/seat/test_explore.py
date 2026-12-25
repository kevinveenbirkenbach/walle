import math
import random
import time

from walle_cozmo.body.curve import Place
from walle_cozmo.seat import explore, ride
from walle_cozmo.seat.wish import NOTHING

from ._driver import STILL, DrivenHousehold, Driver

STILL_WITHIN = 0.2


class TestExplorer(DrivenHousehold):
    place = "table"

    def explorer(self) -> Driver:
        self.world.firmware_stops_at_edge = True
        driver = self.ready(400.0, 150.0, 0.0)
        driver.hold()
        driver.say("explore", True)
        self.until_it_rolls()
        self.assertGreater(driver.state["explores"], 290)
        return driver

    def test_it_turns_away_from_edges_and_stays_on_the_table(self) -> None:
        self.change(explore, "LEGS_MM", (2000.0, 2000.0))
        self.world.size = (480.0, 480.0)
        random.seed(5)
        self.addCleanup(random.seed)
        driver, edges, was = self.explorer(), 0, False
        ends = time.monotonic() + 30.0
        while time.monotonic() < ends and edges < 3:
            edges += self.world.edge and not was
            was = self.world.edge
            self.assertFalse(self.world.fell)
            time.sleep(0.005)
        self.assertEqual(edges, 3)
        self.assertGreater(driver.state["explores"], 0, driver.state)
        self.assertLessEqual(self.world.fastest_track, 60.1)

    def test_a_stick_that_was_held_until_just_now_does_not_end_it(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        driver.hold(ahead=1.0)
        self.until_it_rolls()
        driver.fall_silent()
        driver.say("explore", True)
        driver.speak_again()
        time.sleep(0.5)
        self.assertGreater(driver.state["explores"], 0)

    def wait_until_it_explores_no_more(self, driver: Driver) -> None:
        self.wait_for(lambda: driver.state["explores"] == 0)

    def test_any_touch_of_the_stick_takes_over_at_once(self) -> None:
        driver = self.explorer()
        driver.hold(turn=1.0)
        self.wait_within(0.6, lambda: self.world.spin > 0.9)
        self.assertEqual(driver.state["explores"], 0)
        driver.let_go()
        self.seconds_until_still()
        time.sleep(0.5)
        self.assertFalse(self.world.rolling)

    def test_everything_that_stops_a_person_stops_it(self) -> None:
        for name, end in {
            "a lift": self.cozmo.lift,
            "stop": lambda: self.order("stop"),
        }.items():
            with self.subTest(name):
                driver = self.explorer()
                end()
                self.assertLess(self.seconds_until_still(), STILL_WITHIN)
                self.wait_until_it_explores_no_more(driver)
                time.sleep(1.5)
                self.assertFalse(self.world.rolling)
                driver.close()

    def test_it_stops_when_it_is_blocked(self) -> None:
        driver = self.explorer()
        self.world.held = True
        self.wait_for(lambda: driver.state["explores"] == 0)
        self.assertEqual(driver.state["stopped"], "blocked")
        self.assertLess(self.seconds_until_still(), STILL_WITHIN)

    def test_it_stops_when_the_battery_is_low(self) -> None:
        driver = self.explorer()
        self.cozmo.voltage = 3.4
        self.wait_for(lambda: driver.state["explores"] == 0)
        self.assertLess(self.seconds_until_still(), STILL_WITHIN)
        self.wait_for(lambda: driver.state["why"] == "low")

    def test_it_rests_while_the_page_is_silent_and_ends_when_it_stays_so(self) -> None:
        driver = self.explorer()
        for silence, goes_on in ((1.0, True), (ride.GONE + 0.5, False)):
            with self.subTest(silence=silence):
                driver.fall_silent()
                self.assertLess(self.seconds_until_still(), 1.0)
                time.sleep(silence)
                self.assertFalse(self.world.rolling)
                driver.speak_again()
                time.sleep(0.8)
                self.assertEqual(self.world.rolling, goes_on)

    def test_it_stops_after_its_minutes(self) -> None:
        self.change(explore, "MINUTES", 1.5 / 60)
        driver = self.ready(450.0, 200.0, 0.0)
        driver.hold()
        begin = time.monotonic()
        driver.say("explore", True)
        self.until_it_rolls()
        self.wait_for(lambda: driver.state["explores"] == 0)
        self.assertLess(self.seconds_until_still(), STILL_WITHIN)
        self.assertLess(time.monotonic() - begin, 2.0)
        self.assertEqual(driver.say("wish", STILL)["seat"], "yours")


class TestGoal(DrivenHousehold):
    awake = False

    def test_a_goal_decides_the_way(self) -> None:
        asked = []

        def to_the_left(here: Place) -> float:
            asked.append(here)
            return math.pi / 2

        here = Place(0.0, 0.0, 0.0)
        self.change(explore, "LEGS_MM", (100.0, 100.0))
        explorer = explore.Explorer(to_the_left, here)
        self.assertGreater(explorer.wish(here).ahead, 0.0)
        there = Place(101.0, 0.0, 0.0)
        self.assertGreater(explorer.wish(there).turn, 0.0)
        self.assertEqual(asked, [there])
        self.assertNotEqual(explorer.wish(Place(101.0, 0.0, math.pi / 2)), NOTHING)
