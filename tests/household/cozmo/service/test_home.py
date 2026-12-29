import math
import time
from unittest import mock

from pycozmo import charger_handling
from walle_cozmo.body import home, limits

from ._household import Household
from .robot import _cozmo
from .robot._world import DOCKED, Charger

STALL = 0.3
SELDOM = 0.2
IN_FRONT = str(round(charger_handling.PREDOCK_DISTANCE - DOCKED))
MEASURED_TOO_FAR = 3.4, 5.7


class Homeward(Household):
    def assert_waits_in_front(self) -> None:
        self.set_state("guest")
        self.assertEqual(self.order("go-home")[0], 1)
        self.assertEqual(self.cozmo.pictures, 0)
        self.assertFalse(self.world.on_charger or self.world.rolling)
        along, left = self.world.charger.seen_from(self.world.x, self.world.y)
        self.assertAlmostEqual(along, charger_handling.PREDOCK_DISTANCE, delta=25.0)
        self.assertAlmostEqual(left, 0.0, delta=25.0)


class TestHome(Homeward):
    def test_it_finds_its_charger_from_somewhere_else(self) -> None:
        self.put(380.0, 330.0, 150.0)
        self.assertIsNone(self.robot.charger.pose)
        code, sentence, _ = self.order("go-home")
        self.assertEqual(code, 0, sentence)
        self.assertTrue(self.world.on_charger)
        self.assertFalse(self.world.fell or self.world.rolling)
        self.wait_for(lambda: not self.cozmo.streaming)
        self.assertEqual(self.order("go-home")[0], 0)

    def turn_once_round(self) -> tuple[float, float]:
        self.put(450.0, 350.0, 0.0)
        for _ in range(4):
            self.assertEqual(self.order("turn", "90")[0], 0)
        self.hear_where_it_stands()
        return math.degrees(self.robot.pose.rotation.angle_z.radians), math.degrees(self.world.heading)

    def test_turns_add_up_although_the_robot_seldom_says_where_it_stands(self) -> None:
        self.change(_cozmo, "REPORTS", SELDOM)
        said, _ = self.turn_once_round()
        self.assertAlmostEqual(said, 0.0, delta=1.0)

    def test_the_simulated_robot_turns_too_far_like_the_real_one(self) -> None:
        said, really = self.turn_once_round()
        least, most = MEASURED_TOO_FAR
        self.assertTrue(least < really - said < most, (said, really))

    def test_a_stalled_machine_does_not_carry_it_past_its_charger(self) -> None:
        wait = self.cozmo._quit.wait

        def stalled(seconds: float) -> bool:
            if self.docks():
                time.sleep(STALL)
            return wait(seconds)

        self.change(self.cozmo._quit, "wait", stalled)
        self.put(380.0, 330.0, 150.0)
        code, sentence, _ = self.order("go-home")
        self.assertEqual(code, 0, sentence)
        self.assertTrue(self.world.on_charger)

    def test_it_gives_up_after_three_tries_and_never_falls(self) -> None:
        self.world.charger_hidden = True
        self.world.firmware_stops_at_edge = False
        self.put(780.0, 350.0, 0.0)
        self.change(charger_handling, "SEARCH_STEP", math.radians(180.0))
        with mock.patch.object(charger_handling, "find_charger", wraps=charger_handling.find_charger) as search:
            code, sentence, _ = self.order("go-home")
        self.assertEqual(code, 1)
        self.assertEqual(search.call_count, 3)
        self.assertRegex(sentence, r"[0-9]+ cm")
        self.assertFalse(self.world.fell or self.world.rolling)
        self.assertEqual(self.order("status")[0], 0)

    def test_it_keeps_its_camera_off_while_guests_are_here(self) -> None:
        x, y, heading = self.world.charger.dock()
        self.put(x, y, math.degrees(heading))
        self.leave_charger()
        self.assert_waits_in_front()

    def test_guests_who_come_on_the_way_end_the_search(self) -> None:
        self.put(420.0, 300.0, 120.0)
        order = self.roll("go-home", "")
        self.wait_for(lambda: self.cozmo.streaming)
        self.set_state("guest")
        self.assertLess(self.wait_for(lambda: not self.cozmo.streaming), 0.5)
        self.wait_within(6.0, lambda: order.answer is not None)
        self.assertFalse(order.answer.ok)
        self.assertFalse(self.cozmo.streaming)

    def test_it_gets_off_the_ramp_it_was_stopped_on(self) -> None:
        self.stop_on_the_ramp()
        self.assertTrue(self.world.edge)
        code, sentence, _ = self.order("go-home")
        self.assertEqual(code, 0, sentence)
        self.assertTrue(self.world.on_charger)

    def test_it_backs_off_an_edge_before_it_looks_around(self) -> None:
        self.world.firmware_stops_at_edge = False
        self.world.size = (400.0, 700.0)
        self.assertEqual(self.order("drive", "400")[0], 1)
        with mock.patch.object(home.Home, "_attempt", autospec=True, side_effect=home.Home._attempt) as attempt:
            code, sentence, _ = self.order("go-home")
        self.assertEqual((code, attempt.call_count), (0, 1), sentence)
        self.assertFalse(self.world.fell)

    def test_it_asks_for_help_when_it_was_put_down_at_an_edge(self) -> None:
        self.put(880.0, 350.0, 0.0)
        self.assertEqual(self.order("go-home")[0], 1)
        self.assertEqual(self.world.travelled + self.world.turned, 0.0)


class TestBehindTheCharger(Household):
    charger = Charger(400.0, 350.0, 0.0)

    def test_it_drives_around_its_charger(self) -> None:
        ways = (("drive", "200"), ("turn", "90"), ("drive", "200"), ("turn", "90"), ("drive", "450"), ("turn", "90"))
        for order in (*ways, ("drive", "200")):
            self.assertEqual(self.order(*order)[0], 0)
        self.set_state("guest")
        order = self.order_in_background("go-home", "")
        while order.answer is None:
            along, left = self.world.charger.seen_from(self.world.x, self.world.y)
            self.assertFalse(-20.0 < along < 90.0 and abs(left) < 45.0)
            time.sleep(0.02)
        along, _ = self.world.charger.seen_from(self.world.x, self.world.y)
        self.assertAlmostEqual(along, charger_handling.PREDOCK_DISTANCE, delta=25.0)


class TestInANarrowPlace(Homeward):
    charger = Charger(60.0, 110.0, 0.0)

    def test_it_waits_in_front_without_going_around(self) -> None:
        self.world.size = (900.0, 220.0)
        self.assertEqual(self.order("drive", "100")[0], 0)
        self.assert_waits_in_front()

    def test_it_does_not_trust_its_charger_after_a_push(self) -> None:
        self.assertEqual(self.order("drive", "200")[0], 0)
        self.cozmo.push(100.0, 0.0, noticed=True)
        self.wait_for(lambda: self.robot.charger.pose is None)


class TestDocking(Household):
    charger = Charger(40.0, 350.0, 0.0)

    def setUp(self) -> None:
        super().setUp()
        self.assertEqual(self.order("drive", IN_FRONT)[0], 0)
        self.assertEqual(self.order("turn", "180")[0], 0)
        self.order_in_background("go-home", "")
        self.wait_for(self.docks)
        self.travelled = self.world.travelled

    def test_it_stops_when_somebody_takes_the_charger_away(self) -> None:
        self.world.charger = Charger(5000.0, 350.0, 0.0)
        self.wait_for(lambda: self.robot.charger.pose is None)
        self.assertLess(self.world.travelled - self.travelled, limits.STEP_MM + 5.0)
        self.assertEqual(self.order("stop")[0], 0)
        self.assertFalse(self.world.fell)

    def test_a_cut_connection_ends_the_way_onto_the_charger(self) -> None:
        self.cozmo.cut()
        self.wait_for(lambda: self.robot is None)
        self.assertFalse(self.world.rolling)
        self.assertLess(self.world.travelled - self.travelled, limits.STEP_MM + 5.0)
