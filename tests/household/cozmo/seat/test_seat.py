import contextlib
import math
import socket
import threading
import time
from collections.abc import Callable
from functools import partial

from walle_cozmo import house, service
from walle_cozmo.body import limits
from walle_cozmo.seat import ride, seat, wheels

from ._driver import STILL, DrivenHousehold

SECOND = 1.0
SOON = 0.2
FALLEN = 0.5
LONGEST = wheels.SECONDS + wheels.LEAD


class TestDriving(DrivenHousehold):
    def test_a_held_stick_drives_without_a_break_and_never_too_fast(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        driver.hold(ahead=1.0, turn=0.6)
        self.until_it_rolls()
        speeds = self.during(2.5, lambda: self.world.speed)
        self.assertGreater(min(speeds), 0.0)
        driver.hold(ahead=1.0, turn=-1.0)
        self.wait_for(lambda: self.world.spin < 0.0)
        driver.let_go()
        self.assertLess(self.seconds_until_still(), 2 * SOON)
        self.assertGreater(self.world.bends, 6)
        self.assertEqual(self.world.strayed, 0)
        self.assertLessEqual(self.world.fastest_track, limits.SEAT_SPEED + 0.01)

    def test_the_stick_goes_every_way_on_the_floor(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        ways = {
            "ahead": ({"ahead": 1.0}, lambda: self.world.speed > 0),
            "back": ({"ahead": -1.0}, lambda: self.world.speed < 0),
            "left": ({"turn": 1.0}, lambda: self.world.spin > 0 and not self.world.speed),
            "right": ({"turn": -1.0}, lambda: self.world.spin < 0 and not self.world.speed),
            "back and left": ({"ahead": -1.0, "turn": 0.5}, lambda: self.world.speed < 0 and self.world.spin > 0),
        }
        for name, (sticks, reached) in ways.items():
            with self.subTest(name):
                driver.hold(**sticks)
                self.wait_within(SECOND, reached)
        self.assertEqual(self.world.strayed, 0)

    def test_it_says_where_it_stands_before_the_first_metre(self) -> None:
        self.put(450.0, 350.0, 0.0)
        driver = self.sit_down()
        driver.hold(ahead=1.0)
        self.wait_for(lambda: driver.state.get("why") == "place")
        time.sleep(0.3)
        self.assertEqual(self.world.travelled, 0.0)
        driver.say("place", "floor")
        self.until_it_rolls()

    def test_after_a_lift_the_seat_asks_again(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        driver.hold(ahead=1.0)
        self.until_it_rolls()
        self.cozmo.lift()
        self.assertLess(self.seconds_until_still(), SOON)
        driver.let_go()
        self.cozmo.put_down(450.0, 350.0, 0.0)
        self.wait_for(lambda: not self.robot.lifted)
        travelled = self.world.travelled
        driver.hold(ahead=1.0)
        self.wait_for(lambda: driver.state["why"] == "place")
        time.sleep(0.3)
        self.assertEqual(self.world.travelled, travelled)
        driver.say("place", "table")
        self.until_it_rolls()


class TestEnding(DrivenHousehold):
    def setUp(self) -> None:
        super().setUp()
        self.driver = self.ready(300.0, 300.0, 0.0)
        self.driver.hold(ahead=1.0, turn=0.3)
        self.until_it_rolls()
        time.sleep(0.5)

    def test_a_silent_driver_ends_the_motion(self) -> None:
        self.driver.fall_silent()
        self.assertLess(self.seconds_until_still(), SECOND)
        time.sleep(0.5)
        self.assertFalse(self.world.rolling)
        self.assertEqual(self.driver.say("wish", STILL)["seat"], "yours")

    def test_a_driver_who_is_gone_ends_the_motion_and_frees_the_seat(self) -> None:
        self.driver.connection.shutdown(2)
        self.assertLess(self.seconds_until_still(), SECOND)
        self.wait_for(lambda: not self.service.seat.is_held_by(self.driver) and self.order("face", "happy")[0] == 0)

    def test_a_cut_link_to_the_robot_ends_the_motion(self) -> None:
        self.cozmo.cut()
        self.assertLess(self.seconds_until_still(), SECOND)
        travelled = self.world.travelled
        self.wait_for(lambda: self.driver.state["robot"] == "silent")
        self.assertEqual(self.world.travelled, travelled)

    def test_every_curve_ends_by_itself_when_the_program_dies(self) -> None:
        self.change(seat.Seat, "_tick", lambda *_: None)
        self.change(seat.Seat, "hear", lambda *_: None)
        self.assertLess(self.seconds_until_still(), LONGEST + SOON)

    def test_a_late_wish_moves_nothing(self) -> None:
        self.driver.fall_silent()
        self.seconds_until_still()
        self.driver.state["tick"] -= seat.LATE_MS + 100
        for _ in range(5):
            tick = self.driver.state["tick"] - seat.LATE_MS - 100
            answer = self.driver.raw(
                b'{"seen": %d, "wish": {"ahead": 1, "turn": 0, "head": 0, "lift": 0, "fast": false}}' % tick
            )
            self.assertTrue(answer["late"])
            time.sleep(0.05)
        self.assertFalse(self.world.rolling)

    def test_a_wrong_message_stops_the_robot_and_the_service_lives(self) -> None:
        self.driver.fall_silent()
        for line in (
            b'{"seen": 1}',
            b'{"seen": 1, "wish": {"ahead": 2, "turn": 0, "head": 0, "lift": 0, "fast": false}}',
            b'{"seen": 1, "wish": {"ahead": NaN, "turn": 0, "head": 0, "lift": 0, "fast": false}}',
            b'{"seen": 1, "wish": {"ahead": 1%b, "turn": 0, "head": 0, "lift": 0, "fast": false}}' % (b"0" * 900),
            b'{"seen": 1, "wish": {"ahead": true, "turn": 0, "head": 0, "lift": 0, "fast": false}}',
            b'{"seen": 1, "wish": {"ahead": 1}}',
            b'{"seen": 1, "place": "shelf"}',
            b'{"seen": 1, "do": ["happy"]}',
            b"[" * 5000,
            b"no json",
        ):
            with self.subTest(line=line[:60]):
                self.assertIn("wrong", self.driver.raw(line))
        self.assertLess(self.seconds_until_still(), SOON)
        self.assertEqual(self.order("status")[0], 0)


class TestStopping(DrivenHousehold):
    def setUp(self) -> None:
        super().setUp()
        self.world.firmware_stops_at_edge = False

    def rolls(self, **sticks: float) -> None:
        self.driver = self.ready(450.0, 200.0, 0.0)
        self.driver.hold(**sticks)
        self.until_it_rolls()

    def test_an_edge_ends_the_motion_and_only_the_way_back_is_open(self) -> None:
        self.rolls(ahead=1.0)
        self.wait_for(lambda: self.world.edge)
        self.assertLess(self.seconds_until_still(), SOON)
        self.wait_for(lambda: self.driver.state["stopped"] == "edge")
        x = self.world.x
        time.sleep(0.4)
        self.assertEqual(self.world.x, x)
        self.driver.let_go()
        self.wait_for(lambda: self.robot.guard.reason is None)
        for sticks in ({"ahead": 1.0}, {"turn": 1.0}, {"ahead": 0.5, "turn": -1.0}):
            self.driver.hold(**sticks)
            self.wait_for(lambda: self.driver.state["why"] == "edge")
            self.assertFalse(self.world.rolling)
        self.driver.hold(ahead=-1.0)
        self.wait_for(lambda: not self.world.edge)
        self.assertFalse(self.world.fell)

    def test_the_edge_sensor_is_on_again_after_the_way_back(self) -> None:
        self.rolls(ahead=1.0)
        self.wait_for(lambda: self.driver.state["stopped"] == "edge")
        self.driver.let_go()
        self.wait_for(lambda: self.robot.guard.reason is None)
        self.driver.hold(ahead=-1.0)
        self.wait_for(lambda: self.robot.guard.blind)
        self.wait_for(lambda: self.world.x < 830.0)
        self.assertFalse(self.robot.guard.blind)
        self.wait_for(lambda: self.world.stop_on_edge)

    def test_a_lift_ends_the_motion(self) -> None:
        self.rolls(ahead=1.0, turn=0.4)
        self.cozmo.lift()
        self.assertLess(self.seconds_until_still(), SOON)

    def test_tipping_over_ends_the_motion(self) -> None:
        self.rolls(turn=1.0)
        self.world.tipped = True
        self.assertLess(self.seconds_until_still(), FALLEN)

    def test_stop_works_for_everybody_and_the_held_stick_does_not_go_on(self) -> None:
        self.rolls(ahead=0.3, turn=1.0)
        begin = time.perf_counter()
        stop = self.order_in_background("stop", "")
        self.seconds_until_still()
        self.assertLess(time.perf_counter() - begin, SOON)
        self.assertTrue(stop.result().ok)
        self.assertEqual(self.driver.state["stopped"], "order")
        time.sleep(ride.FRESH + 1.2)
        self.assertFalse(self.world.rolling)
        self.driver.let_go()
        time.sleep(0.3)
        self.driver.hold(turn=1.0)
        self.until_it_rolls()

    def test_no_stop_of_the_driver_counts_as_letting_go_of_the_stick(self) -> None:
        self.rolls(turn=1.0)
        for name, say in {
            "a stop": lambda: self.driver.say("stop", True),
            "a wrong message": lambda: self.driver.raw(b'{"seen": 1, "wish": {"ahead": 2}}'),
        }.items():
            with self.subTest(name):
                say()
                self.seconds_until_still()
                time.sleep(ride.REST_AFTER_STOP + 0.5)
                self.assertFalse(self.world.rolling)
                self.driver.let_go()
                self.driver.hold(turn=1.0)
                self.until_it_rolls()

    def test_who_lets_go_right_after_a_stop_drives_on_after_the_rest(self) -> None:
        self.rolls(turn=1.0)
        begin = time.monotonic()
        self.assertEqual(self.order("stop")[0], 0)
        self.driver.let_go()
        self.driver.hold(turn=1.0)
        self.until_it_rolls()
        self.assertGreater(time.monotonic() - begin, ride.REST_AFTER_STOP)

    def test_a_second_stop_holds_although_the_driver_has_let_go_after_the_first(self) -> None:
        self.rolls(turn=1.0)
        self.assertEqual(self.order("stop")[0], 0)
        self.driver.let_go()
        self.driver.hold(turn=1.0)
        time.sleep(0.3)
        self.assertEqual(self.order("stop")[0], 0)
        time.sleep(ride.REST_AFTER_STOP + 0.5)
        self.assertFalse(self.world.rolling)

    def test_stop_gets_through_while_hundreds_call(self) -> None:
        self.rolls(turn=1.0)
        for _ in range(300):
            caller = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.addCleanup(caller.close)
            caller.connect(str(self.path))
            with contextlib.suppress(OSError):
                caller.sendall(b"{")
        self.assertLessEqual(sum(thread.name == "caller" for thread in threading.enumerate()), service.MAX_CALLERS + 2)
        self.assertTrue(self.world.rolling)
        code, sentence, _ = self.order("stop")
        self.assertEqual(code, 0, sentence)
        self.assertLess(self.seconds_until_still(), SOON)

    def test_a_gap_in_the_network_does_not_count_as_letting_go(self) -> None:
        self.rolls(turn=1.0)
        self.assertTrue(self.order("stop"))
        self.driver.fall_silent()
        time.sleep(ride.REST_AFTER_STOP + 0.2)
        self.driver.speak_again(turn=1.0)
        time.sleep(0.6)
        self.assertFalse(self.world.rolling)
        self.driver.let_go()
        self.driver.hold(turn=1.0)
        self.until_it_rolls()

    def test_the_driver_can_stop_too(self) -> None:
        self.rolls(turn=1.0)
        begin = time.perf_counter()
        self.driver.say("stop", True)
        self.seconds_until_still()
        self.assertLess(time.perf_counter() - begin, SOON)

    def test_wheels_that_do_not_get_further_are_stopped(self) -> None:
        self.world.held = True
        self.rolls(ahead=1.0)
        self.wait_for(lambda: self.driver.state["stopped"] == "blocked")
        self.assertLess(self.seconds_until_still(), SOON)


class TestOneDriver(DrivenHousehold):
    def test_a_second_driver_steers_nothing(self) -> None:
        first = self.ready(450.0, 350.0, 0.0)
        second = type(first)(self.path)
        self.addCleanup(second.close)
        self.assertEqual(second.state["seat"], "taken")
        self.assertIn("a driver", second.state["refused"])
        with self.assertRaises(OSError):
            for _ in range(5):
                second.say("wish", {**STILL, "ahead": 1.0})
        self.assertFalse(self.world.rolling)
        self.assertEqual(first.say("wish", STILL)["seat"], "yours")

    def test_the_orders_of_walle_get_busy_and_work_afterwards(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        for order in (("drive", "50"), ("say", "hello"), ("look",), ("go-home",), ("face", "happy")):
            with self.subTest(order=order):
                code, sentence, _ = self.order(*order)
                self.assertEqual(code, 1)
                self.assertIn("busy with a driver", sentence)
        self.assertEqual(self.order("status")[0], 0)
        self.assertEqual(self.order("stop")[0], 0)
        driver.say("leave", True)
        self.wait_for(lambda: self.order("drive", "50")[0] == 0)

    def test_the_seat_frees_itself_when_nobody_touches_anything(self) -> None:
        self.change(seat, "FREE_SECONDS", 0.8)
        driver = self.ready(450.0, 350.0, 0.0)
        driver.hold(turn=0.5)
        time.sleep(1.2)
        self.assertTrue(self.world.rolling)
        driver.let_go()
        begin = time.monotonic()
        self.wait_for(lambda: self.order("drive", "50")[0] == 0)
        self.assertGreater(time.monotonic() - begin, 0.6)

    def test_a_robot_that_sleeps_takes_no_driver(self) -> None:
        self.cozmo.cut()
        self.wait_for(lambda: self.robot is None)
        driver = type(self).ready.__globals__["Driver"](self.path)
        self.addCleanup(driver.close)
        self.assertEqual((driver.state["seat"], driver.state["robot"]), ("free", "asleep"))


class TestTable(DrivenHousehold):
    place = "table"

    def test_it_backs_up_over_known_ground_only(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        driver.hold(ahead=-1.0)
        self.wait_for(lambda: driver.state["why"] == "ground")
        self.assertEqual(self.world.travelled, 0.0)
        driver.hold(ahead=1.0)
        self.wait_for(lambda: self.world.x > 550.0)
        driver.let_go()
        self.seconds_until_still()
        turned_around = self.world.x
        driver.hold(ahead=-1.0, turn=0.5)
        self.until_it_rolls()
        self.wait_for(lambda: driver.state["why"] == "ground")
        self.seconds_until_still()
        gone = turned_around - self.world.x
        self.assertLessEqual(gone, limits.MAX_BACK_MM + 1.0)
        self.assertGreater(gone, limits.MAX_BACK_MM - 12.0)
        self.assertAlmostEqual(self.world.turned, 0.0, delta=0.02)
        driver.let_go()
        time.sleep(0.2)
        driver.hold(ahead=-1.0)
        time.sleep(0.6)
        self.assertLessEqual(turned_around - self.world.x, limits.MAX_BACK_MM + 1.0)

    def test_it_goes_back_the_way_it_came_with_every_turn(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        came = [(self.world.x, self.world.y, self.world.heading)]

        def is_there(reached: Callable[[], bool]) -> bool:
            came.append(self.where())
            return reached()

        for sticks, reached in (
            ({"ahead": 0.3}, lambda: self.world.x > 453.0),
            ({"turn": 0.4}, lambda: self.world.heading > 0.2),
            ({"turn": -0.4}, lambda: self.world.heading < 0.2),
        ):
            driver.hold(**sticks)
            self.wait_for(partial(is_there, reached))
        driver.let_go()
        self.seconds_until_still()
        self.wait_for(lambda: not self.robot.rolling)
        driver.hold(ahead=-0.6)
        back = []
        self.wait_for(lambda: back.append(self.where()) or driver.state["why"] == "ground")
        for x, y, heading in back[::20]:
            self.assertLess(min(self.apart(place, (x, y, heading)) for place in came), 6.0)
        self.assertLess(self.apart(back[-1], came[0]), 10.0)

    def test_a_turn_after_a_flat_way_to_an_edge_does_not_swing_its_back_over_it(self) -> None:
        for degrees in (15.0, 8.0):
            with self.subTest(degrees=degrees):
                self.meet_the_edge_and_turn_away(degrees)
                self.assertFalse(self.world.fell)

    def meet_the_edge_and_turn_away(self, degrees: float) -> None:
        driver = self.ready(400.0, 688.0 - 100.0 * math.sin(math.radians(degrees)), degrees)
        driver.hold(ahead=1.0)
        self.wait_for(lambda: driver.state["stopped"] == "edge")
        driver.let_go()
        time.sleep(0.4)
        driver.hold(ahead=-1.0)
        time.sleep(0.5)
        driver.hold(turn=-1.0)
        self.wait_for(lambda: self.world.heading < math.radians(-60.0))
        driver.close()

    def test_a_new_driver_still_knows_the_way_back_from_an_edge(self) -> None:
        driver = self.ready(800.0, 350.0, 0.0)
        driver.hold(ahead=1.0)
        self.wait_for(lambda: driver.state["stopped"] == "edge")
        driver.close()
        self.wait_for(lambda: self.service.seat.state(None)["seat"] == "free")
        driver = self.sit_down()
        self.wait_for(lambda: "place" in driver.say("wish", STILL))
        driver.say("place", "table")
        stood_at = self.world.x
        driver.hold(ahead=-1.0)
        self.wait_for(lambda: self.world.x < stood_at - 40.0)
        self.assertFalse(self.world.edge)

    def where(self) -> tuple[float, float, float]:
        return self.world.x, self.world.y, self.world.heading

    @staticmethod
    def apart(one: tuple[float, float, float], other: tuple[float, float, float]) -> float:
        return math.dist(one[:2], other[:2]) + limits.HALF_TRACK_MM * abs(one[2] - other[2])

    def test_a_push_on_the_way_back_stops_it(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        driver.hold(ahead=1.0)
        self.wait_for(lambda: self.world.x > 540.0)
        driver.hold(ahead=-1.0)
        self.wait_for(lambda: self.world.speed < 0.0)
        self.cozmo.push(-60.0, 0.0, noticed=True)
        self.assertLess(self.seconds_until_still(), SOON)
        self.wait_for(lambda: driver.state["stopped"] == "pushed")

    def test_an_edge_found_in_a_turn_opens_the_way_back_round(self) -> None:
        self.world.firmware_stops_at_edge = True
        driver = self.ready(880.0, 350.0, 90.0)
        driver.hold(turn=-0.6)
        self.wait_for(lambda: driver.state["stopped"] == "edge")
        driver.let_go()
        self.wait_for(lambda: self.robot.guard.reason is None)
        for sticks in ({"turn": -0.6}, {"turn": 0.6}, {"ahead": 1.0}):
            driver.hold(**sticks)
            self.wait_for(lambda: driver.state["why"] == "edge")
        heading = self.world.heading
        driver.hold(ahead=-0.6)
        self.wait_for(lambda: self.world.heading > heading + math.radians(20.0))
        self.wait_within(LONGEST, lambda: self.world.stop_on_edge)
        self.assertFalse(self.world.edge)
        driver.hold(ahead=1.0, turn=-0.6)
        self.wait_for(lambda: driver.state["stopped"] == "edge")
        self.assertFalse(self.world.fell)


class TestCharger(DrivenHousehold):
    def test_it_leaves_its_charger_straight_and_sees_again_afterwards(self) -> None:
        driver = self.sit_down()
        self.wait_for(lambda: "place" in driver.say("wish", STILL))
        driver.say("place", "table")
        for sticks in ({"ahead": -1.0}, {"turn": 1.0}):
            driver.hold(**sticks)
            self.wait_for(lambda: driver.state["why"] == "charger")
        self.assertEqual(self.world.travelled + self.world.turned, 0.0)
        driver.hold(ahead=1.0, turn=0.4)
        self.wait_for(lambda: self.robot.guard.blind)
        self.wait_for(lambda: self.world.turned > 0.2)
        self.assertFalse(self.robot.guard.blind)
        self.assertGreater(self.world.x, 180.0)
        self.assertEqual(self.world.strayed, 0)

    def test_it_can_stop_on_the_ramp_and_go_on(self) -> None:
        driver = self.sit_down()
        self.wait_for(lambda: "place" in driver.say("wish", STILL))
        driver.say("place", "table")
        driver.hold(ahead=1.0)
        self.wait_for(lambda: self.world.edge)
        driver.let_go()
        self.seconds_until_still()
        self.wait_for(lambda: self.world.stop_on_edge)
        driver.hold(ahead=1.0)
        self.wait_for(lambda: self.world.x > 230.0)

    def test_it_does_not_leave_its_charger_over_an_edge(self) -> None:
        self.world.size = (200.0, 700.0)
        driver = self.sit_down()
        self.wait_for(lambda: "place" in driver.say("wish", STILL))
        driver.say("place", "table")
        driver.hold(ahead=1.0)
        self.wait_for(lambda: "edge" in (driver.state["why"], driver.state["stopped"]))
        self.assertFalse(self.world.fell)


class TestQuietHours(DrivenHousehold):
    def test_the_seat_does_not_drive_in_quiet_hours(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        driver.hold(ahead=1.0)
        self.until_it_rolls()
        self.change(house.House, "quiet", lambda _: True)
        self.assertLess(self.seconds_until_still(), 2 * SOON)
        self.wait_for(lambda: driver.state["why"] == "quiet")
        time.sleep(0.4)
        self.assertFalse(self.world.rolling)
