import math
import time
from functools import partial
from unittest import mock

from pycozmo import protocol_encoder as wire
from pycozmo import robot as body
from walle_cozmo import house
from walle_cozmo.body import limits
from walle_cozmo.seat import actions, ride, seat

from ._driver import STILL, DrivenHousehold

LOWEST, HIGHEST = body.MIN_LIFT_HEIGHT.mm, body.MAX_LIFT_HEIGHT.mm
SOON = 0.4
HOME_SECONDS = 100.0


class TestHead(DrivenHousehold):
    def test_the_head_goes_over_its_whole_range_and_stops_with_the_stick(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        driver.hold(head=1.0)
        self.wait_for(lambda: self.cozmo.head.value > body.MAX_HEAD_ANGLE.radians - 0.02)
        driver.hold(head=-1.0)
        self.wait_for(lambda: self.cozmo.head.value < 0.3)
        driver.let_go()
        self.wait_within(SOON, lambda: not self.cozmo.head.moves)
        self.assertGreater(self.cozmo.head.value, body.MIN_HEAD_ANGLE.radians)
        driver.hold(head=-1.0)
        self.wait_for(lambda: self.cozmo.head.value < body.MIN_HEAD_ANGLE.radians + 0.02)

    def test_the_guard_drops_an_angle_the_head_cannot_reach(self) -> None:
        guard = self.robot.guard
        for angle in (body.MAX_HEAD_ANGLE.radians + 0.1, body.MIN_HEAD_ANGLE.radians - 0.1, math.nan, math.inf):
            with self.subTest(angle=angle):
                before = self.cozmo.received["SetHeadAngle"]
                guard.send(wire.SetHeadAngle(angle_rad=angle, max_speed_rad_per_sec=1.0))
                guard.send(wire.SetHeadAngle(angle_rad=0.1, max_speed_rad_per_sec=1.0))
                self.wait_until_received("SetHeadAngle", before)
                time.sleep(0.05)
                self.assertEqual(self.cozmo.received["SetHeadAngle"], before + 1)


class TestLift(DrivenHousehold):
    def lifted(self) -> bool:
        return self.cozmo.lift_height > LOWEST + 15.0

    def test_the_lift_goes_slowly_over_its_whole_range(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        begin = time.monotonic()
        driver.hold(lift=1.0)
        self.wait_for(lambda: self.cozmo.lift_height > HIGHEST - 1.0)
        self.assertGreater(time.monotonic() - begin, 1.5)
        driver.hold(lift=-1.0)
        self.wait_for(lambda: self.cozmo.lift_height < LOWEST + 1.0)

    def test_a_button_that_stays_held_ends_with_the_lift_standing_still(self) -> None:
        ends = {
            "silent driver": lambda driver: driver.fall_silent(),
            "stop": lambda _: self.order("stop"),
            "cut link": lambda _: self.cozmo.cut(),
        }
        for name, end in ends.items():
            with self.subTest(name):
                driver = self.ready(450.0, 350.0, 0.0)
                driver.hold(lift=1.0)
                self.wait_for(self.lifted)
                end(driver)
                time.sleep(ride.REST_AFTER_STOP + SOON)
                height = self.cozmo.lift_height
                time.sleep(0.3)
                self.assertFalse(self.cozmo.arm.moves)
                self.assertEqual(self.cozmo.lift_height, height)
                driver.close()
                if name != "cut link":
                    self.wait_for(lambda: self.cozmo.lift_height < LOWEST + 2.0)

    def test_it_goes_down_again_when_the_seat_becomes_free(self) -> None:
        for leave in (lambda driver: driver.say("leave", True), lambda driver: driver.close()):
            driver = self.ready(450.0, 350.0, 0.0)
            driver.hold(lift=1.0)
            self.wait_for(self.lifted)
            driver.let_go()
            leave(driver)
            self.wait_for(lambda: self.cozmo.lift_height < LOWEST + 1.0)

    def leave_it_up(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        driver.hold(lift=1.0)
        self.wait_for(lambda: self.cozmo.lift_height > HIGHEST - 5.0)
        driver.let_go()
        self.wait_for(lambda: not self.cozmo.arm.moves)
        driver.say("leave", True)

    def test_a_stop_holds_a_lift_that_goes_down_by_itself(self) -> None:
        self.leave_it_up()
        self.wait_for(lambda: self.cozmo.arm.moves)
        self.assertEqual(self.order("stop")[0], 0)
        self.assertEqual(len(set(self.during(1.5, lambda: self.cozmo.lift_height))), 1)
        self.wait_for(lambda: self.cozmo.lift_height < LOWEST + 1.0)

    def test_a_lift_with_something_below_it_is_left_alone_after_a_few_tries(self) -> None:
        self.change(limits, "LIFT_REST", 0.3)
        before = self.cozmo.received["SetLiftHeight"]
        with mock.patch.object(self.cozmo.arm, "go", lambda *_: None), mock.patch.object(self.cozmo.arm, "value", 0.6):
            self.wait_until_received("SetLiftHeight", before)
            time.sleep(2.0)
            self.assertEqual(self.cozmo.received["SetLiftHeight"], before + limits.LIFT_TRIES)
        self.leave_it_up()
        self.wait_for(lambda: self.cozmo.lift_height < LOWEST + 1.0)

    def test_head_and_lift_rest_in_a_hand_and_in_quiet_hours(self) -> None:
        for name, begin in (
            ("lifted", self.cozmo.lift),
            ("quiet", lambda: self.change(house.House, "quiet", lambda _: "It is late.")),
        ):
            with self.subTest(name):
                driver = self.ready(450.0, 350.0, 0.0)
                driver.hold(lift=1.0)
                self.wait_for(self.lifted)
                driver.let_go()
                self.wait_for(lambda: not self.cozmo.arm.moves)
                begin()
                self.wait_for(lambda: driver.say("wish", STILL)["why"] == name)
                driver.hold(head=1.0, lift=1.0)
                seen = self.during(1.0, lambda: (self.cozmo.head.value, self.cozmo.lift_height))
                self.assertEqual(len(set(seen)), 1)
                driver.let_go()
                before = self.cozmo.received["SetLiftHeight"]
                number = driver.say("wish", STILL)["done"]["number"]
                driver.say("do", "home")
                self.wait_until_done(driver, number + 1)
                self.assertFalse(driver.state["done"]["ok"])
                self.assertEqual(self.cozmo.received["SetLiftHeight"], before)
                driver.close()

    def test_it_stays_down_on_the_charger(self) -> None:
        driver = self.sit_down()
        driver.hold(lift=1.0)
        time.sleep(1.0)
        self.assertLess(self.cozmo.lift_height, LOWEST + 0.5)

    def test_the_guard_keeps_it_down_without_a_driver(self) -> None:
        self.put(450.0, 350.0, 0.0)
        guard = self.robot.guard
        up = wire.SetLiftHeight(height_mm=LOWEST + 8.0, max_speed_rad_per_sec=0.4, accel_rad_per_sec2=1.0)
        guard.send(up)
        time.sleep(0.2)
        self.assertFalse(self.cozmo.arm.moves)
        guard.seated = True
        self.wait_for(lambda: not guard.parked)
        far = wire.SetLiftHeight(height_mm=HIGHEST, max_speed_rad_per_sec=0.4, accel_rad_per_sec2=1.0)
        guard.send(far)
        time.sleep(0.2)
        self.assertLess(self.cozmo.lift_height, LOWEST + 0.5)
        guard.begin()
        with guard.driving(10.0, 0.0):
            guard.send(up)
            time.sleep(0.2)
            self.assertLess(self.cozmo.lift_height, LOWEST + 0.5)
        guard.send(up)
        self.wait_for(lambda: self.cozmo.lift_height > LOWEST + 7.0)

    def test_the_lift_is_never_faster_than_its_limit(self) -> None:
        self.put(450.0, 350.0, 0.0)
        guard = self.robot.guard
        guard.seated = True
        for wanted in (50.0, 0.0, -3.0, math.nan):
            with self.subTest(wanted=wanted):
                before = self.cozmo.received["SetLiftHeight"]
                guard.send(wire.SetLiftHeight(height_mm=LOWEST, max_speed_rad_per_sec=wanted, accel_rad_per_sec2=1.0))
                self.wait_until_received("SetLiftHeight", before)
                self.assertAlmostEqual(self.cozmo.arm.speed, limits.LIFT_SPEED, places=5)


class TestErrands(DrivenHousehold):
    def test_every_face_is_shown(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        for action in actions.ACTIONS:
            if action.order == seat.FACE:
                with self.subTest(action.name):
                    driver.say("do", action.name)
                    self.wait_for(partial(self.shows, action.argument))

    def test_it_says_a_sentence_and_nobody_can_read_it_in_the_log(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        driver.say("say", "a secret for the cat")
        self.wait_until_done(driver, 1)
        self.assertTrue(driver.state["done"]["ok"], driver.state)
        self.assertEqual(self.gateway.asked[0][1]["input"], "a secret for the cat")
        self.assertGreater(len(self.cozmo.sound), 1000)
        self.assertNotIn("secret", self.log.getvalue())
        self.assertNotIn("secret", str(driver.state))

    def test_it_makes_a_sound_while_it_drives(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        driver.hold(turn=0.5)
        self.until_it_rolls()
        driver.say("do", "sound")
        self.wait_for(lambda: len(self.cozmo.sound) > 1000)
        self.assertTrue(self.world.rolling)

    def test_quiet_hours_are_silent(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        self.change(house.House, "quiet", lambda _: True)
        for number, (kind, value) in enumerate((("say", "hello"), ("do", "sound")), 1):
            driver.say(kind, value)
            self.wait_until_done(driver, number)
            self.assertFalse(driver.state["done"]["ok"])
        self.assertFalse(any(self.cozmo.sound))
        self.assertEqual(self.gateway.asked, [])

    def test_it_drives_home_with_its_lift_down_and_the_seat_stays_taken_until_then(self) -> None:
        self.change(seat, "FREE_SECONDS", 1.0)
        driver = self.ready(450.0, 350.0, 180.0)
        driver.hold(lift=1.0)
        self.wait_for(lambda: self.cozmo.lift_height > LOWEST + 15.0)
        driver.let_go()
        driver.say("do", "home")
        self.until_it_rolls()
        self.assertLess(self.cozmo.lift_height, LOWEST + 3.0)
        driver.hold(ahead=1.0, lift=1.0)
        self.assertIn("busy", self.order("drive", "50")[1])
        time.sleep(1.0)
        self.assertLess(self.cozmo.lift_height, LOWEST + 3.0)
        self.wait_within(HOME_SECONDS, lambda: driver.state["done"]["name"] == "home")
        self.assertTrue(driver.state["done"]["ok"], driver.state)
        time.sleep(0.6)
        self.assertTrue(self.world.on_charger, "a held stick drove it off its charger again")
        self.assertEqual(driver.state["stopped"], "home")
        driver.let_go()
        driver.hold(ahead=1.0)
        self.until_it_rolls()

    def test_stop_ends_the_way_home(self) -> None:
        driver = self.ready(450.0, 350.0, 180.0)
        driver.say("do", "home")
        self.until_it_rolls()
        self.assertEqual(self.order("stop")[0], 0)
        self.assertLess(self.seconds_until_still(), 0.2)
        self.wait_for(lambda: driver.say("wish", STILL)["done"]["name"] == "home")
        self.assertFalse(driver.state["done"]["ok"])

    def test_the_way_home_goes_on_when_the_page_closes(self) -> None:
        driver = self.ready(450.0, 350.0, 180.0)
        driver.say("do", "home")
        self.until_it_rolls()
        driver.close()
        self.wait_within(HOME_SECONDS, lambda: self.order("face", "happy")[0] == 0)
        self.assertTrue(self.world.on_charger)


class TestFastGear(DrivenHousehold):
    def test_it_is_for_the_floor_only(self) -> None:
        self.change(limits, "SEAT_FAST_SPEED", 100.0)
        driver = self.ready(300.0, 350.0, 0.0)
        driver.hold(ahead=1.0, fast=True)
        self.wait_for(lambda: self.world.speed > 95.0)
        driver.hold(ahead=1.0)
        self.wait_for(lambda: 0.0 < self.world.speed < 61.0)
        driver.say("place", "table")
        self.world.fastest = 0.0
        driver.hold(ahead=1.0, fast=True)
        time.sleep(0.8)
        self.assertLess(self.world.fastest, 61.0)
