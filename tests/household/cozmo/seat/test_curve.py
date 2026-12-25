import math
import random
import threading
import time
import unittest.mock
from functools import partial

from pycozmo import protocol_encoder as wire
from walle_cozmo.answers import Halted, Reason
from walle_cozmo.body import limits
from walle_cozmo.body.curve import Curve, Place
from walle_cozmo.body.trail import Trail
from walle_cozmo.seat import wheels
from walle_cozmo.seat.wish import NOTHING, Wish

from ._driver import DrivenHousehold

BEHIND = 40.0
KINDS = {
    "a line ahead": (60.0, 0.0),
    "a line back": (-60.0, 0.0),
    "an arc to the left": (40.0, 0.8),
    "an arc to the right": (40.0, -0.8),
    "an arc back": (-40.0, 0.8),
    "a turn on the spot": (0.0, -1.5),
}


class TestCurve(unittest.TestCase):
    def test_an_arc_survives_the_protocol(self) -> None:
        arc = Curve(Place(10.0, 20.0, 0.3), 40.0, 0.8, 0.3).segment()
        self.assertIsInstance(arc, wire.AppendPathSegArc)
        again = wire.AppendPathSegArc.from_bytes(arc.to_bytes())
        self.assertAlmostEqual(again.sweep_rad, 0.24, places=5)
        self.assertAlmostEqual(again.radius_mm, 50.0, places=4)

    def test_two_halves_end_where_the_whole_ends(self) -> None:
        for name, (ahead, turn) in KINDS.items():
            with self.subTest(name):
                start = Place(5.0, -7.0, 2.9)
                whole = Curve(start, ahead, turn, 0.4).end
                halves = Curve(Curve(start, ahead, turn, 0.2).end, ahead, turn, 0.2).end
                self.assertAlmostEqual(math.dist((whole.x, whole.y), (halves.x, halves.y)), 0.0, places=6)
                self.assertAlmostEqual(math.cos(whole.heading - halves.heading), 1.0, places=9)

    def test_no_track_is_too_fast_wherever_the_stick_points(self) -> None:
        for step in range(400):
            angle = step * math.pi / 200
            wish = Wish(
                max(-1.0, min(1.0, 1.5 * math.cos(angle))), max(-1.0, min(1.0, 1.5 * math.sin(angle))), 0, 0, False
            )
            for on_the_spot in (True, False):
                ahead, turn = wheels.mixed(wish, limits.SEAT_SPEED, on_the_spot)
                self.assertLessEqual(Curve(Place(0, 0, 0), ahead, turn, 0.3).wheel_speed, limits.SEAT_SPEED + 1e-6)
        self.assertEqual(wheels.mixed(NOTHING, limits.SEAT_SPEED, False), (0.0, 0.0))

    def test_only_the_floor_allows_a_turn_on_the_spot(self) -> None:
        for turn in (-1.0, -0.2, 0.1, 1.0):
            wish = Wish(0.0, turn, 0.0, 0.0, False)
            self.assertEqual(wheels.mixed(wish, limits.SEAT_SPEED, True)[0], 0.0)
            ahead, turns = wheels.mixed(wish, limits.SEAT_SPEED, False)
            self.assertGreater(ahead / abs(turns), limits.HALF_TRACK_MM)
        back = Wish(-0.5, 1.0, 0.0, 0.0, False)
        self.assertLess(wheels.mixed(back, limits.SEAT_SPEED, False)[0], 0.0)


class TestTrail(unittest.TestCase):
    def follow(self, ways: list[tuple[float, float]]) -> tuple[Trail, Place]:
        trail, here = Trail(), Place(0.0, 0.0, 0.0)
        for ahead, turn in ways:
            for _ in range(50):
                here = Curve(here, ahead, turn, 0.02).end
                trail.came(here)
        return trail, here

    def back(self, trail: Trail, here: Place) -> list[Curve]:
        curves = []
        while (curve := trail.way_back(here, 36.0, 0.3)) is not None:
            curves.append(curve)
            here = curve.end
            trail.went_back(here)
        return curves

    def test_the_way_back_ends_where_it_began_or_after_its_most_millimetres(self) -> None:
        for name, ways in {
            "a short way with a curve": [(20.0, 0.0), (20.0, 0.8)],
            "a turn on the spot at the end": [(30.0, 0.0), (0.0, 1.2)],
            "a long way": [(60.0, 0.0)] * 4,
        }.items():
            with self.subTest(name):
                trail, here = self.follow(ways)
                curves = self.back(trail, here)
                rolled = sum(abs(curve.ahead) * curve.seconds for curve in curves)
                self.assertLessEqual(rolled, limits.MAX_BACK_MM + 1.0)
                self.assertTrue(all(curve.ahead <= 0.0 for curve in curves))
                self.assertTrue(all(curve.seconds <= limits.CURVE_SECONDS for curve in curves))
                end = curves[-1].end
                if len(ways) == 2:
                    self.assertLess(math.dist((end.x, end.y), (0.0, 0.0)), 4.0)
                    self.assertAlmostEqual(end.heading, 0.0, delta=0.1)
                self.assertIsNone(trail.way_back(end, 36.0, 0.3))

    def test_a_full_turn_need_not_be_turned_back(self) -> None:
        trail, here = self.follow([(20.0, 0.0), *[(0.0, 1.5)] * 9])
        turned = sum(abs(curve.sweep) for curve in self.back(trail, here))
        self.assertLess(turned, 2 * math.pi)

    def test_no_ride_ends_before_the_way_back_does(self) -> None:
        for seed in range(300):
            dice = random.Random(seed)
            trail, start = Trail(), Place(450.0, 350.0, 0.0)
            here = self.wander(trail, start, dice)
            speed = dice.choice((3.0, 12.0, 36.0, 60.0))
            while (curve := trail.way_back(here, speed, wheels.SECONDS)) is not None:
                self.assertLessEqual(curve.seconds, wheels.SECONDS)
                here = curve.end
                trail.went_back(here)
            self.assertLess(math.dist((here.x, here.y), (start.x, start.y)), 8.0, f"seed {seed}")

    @staticmethod
    def wander(trail: Trail, here: Place, dice: random.Random) -> Place:
        trail.came(here)
        for _ in range(3):
            ahead, turn = dice.uniform(10.0, 40.0), dice.uniform(-0.6, 0.6)
            for _ in range(10):
                here = Curve(here, ahead, turn, dice.uniform(0.02, 0.05)).end
                trail.came(here)
        return here

    def test_old_ground_does_not_count(self) -> None:
        trail, here = self.follow([(20.0, 0.0)])
        later = time.monotonic() + limits.GROUND_SECONDS + 1.0
        with unittest.mock.patch.object(time, "monotonic", return_value=later):
            self.assertIsNone(trail.way_back(here, 36.0, 0.3))
            trail.came(here)
            self.assertIsNone(trail.way_back(here, 36.0, 0.3))

    def test_a_push_while_the_way_is_written_breaks_nothing(self) -> None:
        trail, here = self.follow([(60.0, 0.0)] * 4)
        length, pushes = trail._length, []

        def pushed() -> float:
            long = length()
            pushes.append(threading.Thread(target=trail.clear))
            pushes[-1].start()
            pushes[-1].join(0.1)
            return long

        with unittest.mock.patch.object(trail, "_length", pushed):
            trail.came(Place(here.x + 3.0, here.y, here.heading))
        for push in pushes:
            push.join()
        self.assertIsNone(trail.way_back(here, 36.0, 0.3))

    def test_it_never_leads_ahead(self) -> None:
        trail, here = self.follow([(30.0, 0.0)])
        behind = Place(here.x - 60.0, here.y, here.heading)
        self.assertIsNone(trail.way_back(behind, 36.0, 0.3))


class TestRobotFollows(DrivenHousehold):
    def test_the_robot_ends_where_the_curve_ends(self) -> None:
        self.put(450.0, 350.0, 30.0)
        self.sit_down()
        guard, motion = self.robot.guard, self.robot.motion
        for number, (name, (ahead, turn)) in enumerate(KINDS.items(), 900):
            with self.subTest(name):
                curve = Curve(motion.here, ahead, turn, 0.4)
                guard.roll()
                guard.curve(curve, number)
                self.until_it_rolls()
                self.seconds_until_still()
                self.wait_for(partial(self.is_near_the_end, curve))
        self.assertEqual((self.world.bends, self.world.strayed), (3, 0))

    def test_ground_from_before_a_lift_is_no_way_back(self) -> None:
        self.cozmo.slow_origin = 0.05
        driver = self.ready(450.0, 350.0, 0.0)
        driver.hold(ahead=-1.0)
        self.wait_for(lambda: self.robot.motion.here.x < -2 * BEHIND)
        driver.hold(ahead=1.0)
        self.wait_for(lambda: self.robot.motion.here.x > -BEHIND)
        self.cozmo.lift()
        self.wait_for(lambda: self.robot.lifted)
        driver.let_go()
        time.sleep(0.3)
        self.cozmo.carry(60.0, 350.0)
        self.wait_for(lambda: not self.robot.lifted)
        time.sleep(0.3)
        self.assertLess(self.robot.motion.known_behind, 1.0)

    def is_near_the_end(self, curve: Curve) -> bool:
        return curve.seconds_left(self.robot.motion.here) < 0.02

    def test_the_guard_refuses_a_curve_over_a_limit(self) -> None:
        self.put(450.0, 350.0, 0.0)
        guard, motion = self.robot.guard, self.robot.motion
        wrong = {
            "too long": (30.0, 0.0, limits.CURVE_SECONDS + 0.1),
            "too fast": (limits.SEAT_SPEED + 5.0, 0.0, 0.3),
            "an outer track that is too fast": (limits.SEAT_SPEED, 0.5, 0.3),
            "too fast a turn": (0.0, limits.SEAT_TURN + 0.2, 0.3),
            "no number": (math.nan, 0.0, 0.3),
            "no length": (30.0, 0.0, 0.0),
        }
        self.sit_down()
        for name, (ahead, turn, seconds) in wrong.items():
            with self.subTest(name):
                guard.begin()
                guard.roll()
                with self.assertRaises(Halted) as halted:
                    guard.curve(Curve(motion.here, ahead, turn, seconds), 1)
                self.assertIs(halted.exception.reason, Reason.LIMIT)
        self.assertEqual(self.world.travelled + self.world.turned, 0.0)

    def test_without_a_driver_no_curve_passes(self) -> None:
        self.put(450.0, 350.0, 0.0)
        guard = self.robot.guard
        guard.begin()
        guard.roll()
        with self.assertRaises(Halted):
            guard.curve(Curve(self.robot.motion.here, 30.0, 0.0, 0.3), 1)
        self.assertFalse(self.world.rolling)
