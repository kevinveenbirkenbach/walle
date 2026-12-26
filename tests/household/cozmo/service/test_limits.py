import time
from collections.abc import Callable

from walle_cozmo import house
from walle_cozmo.answers import Halted
from walle_cozmo.body import battery, limits, motion

from ._household import Household
from .robot._world import Charger

SOON = 0.2
FALLEN = 0.5
JOLT = 0.15


class TestStopping(Household):
    def setUp(self) -> None:
        super().setUp()
        self.world.firmware_stops_at_edge = False
        self.put(450.0, 200.0, 0.0)

    def seconds_until_still(self) -> float:
        return self.wait_for(lambda: not self.world.rolling)

    def test_an_edge_ends_the_motion(self) -> None:
        order = self.roll("drive", "500")
        self.wait_for(lambda: self.world.edge)
        self.assertLess(self.seconds_until_still(), SOON)
        self.assertFalse(order.result().ok)
        self.assertFalse(self.world.fell)
        self.assertEqual(self.order("drive", "50")[0], 1)
        self.assertEqual(self.order("turn", "90")[0], 1)
        self.assertEqual(self.order("drive", "-60")[0], 0)
        self.assertEqual(self.order("turn", "90")[0], 0)
        self.assertFalse(self.world.fell)

    def test_lifting_it_ends_the_motion(self) -> None:
        order = self.roll("drive", "400")
        time.sleep(0.3)
        self.cozmo.lift()
        self.assertLess(self.seconds_until_still(), SOON)
        self.assertFalse(order.result().ok)
        self.assertEqual(self.order("drive", "50")[0], 1)
        self.assertFalse(self.world.rolling)

    def test_it_knows_no_ground_behind_it_after_a_lift(self) -> None:
        self.put(450.0, 350.0, 0.0)
        self.assertEqual(self.order("turn", "180")[0], 0)
        self.assertEqual(self.order("drive", "160")[0], 0)
        self.put(450.0, 200.0, 0.0)
        self.assertEqual(self.order("drive", "-50")[0], 1)
        self.assertAlmostEqual(self.world.travelled, 160.0, delta=2.0)

    def test_it_waits_for_new_coordinates_after_a_lift(self) -> None:
        self.assertEqual(self.order("drive", "300")[0], 0)
        self.cozmo.slow_origin = 0.4
        self.cozmo.lift()
        self.wait_for(lambda: self.robot.lifted)
        self.cozmo.put_down(450.0, 350.0, 90.0)
        travelled = self.world.travelled
        time.sleep(0.2)
        self.assertEqual(self.order("drive", "50")[0], 1)
        self.wait_for(lambda: not self.robot.lifted)
        self.assertEqual(self.order("drive", "50")[0], 0)
        self.assertAlmostEqual(self.world.travelled - travelled, 50.0, delta=3.0)

    def test_tipping_over_ends_the_motion(self) -> None:
        order = self.roll("turn", "180")
        self.world.tipped = True
        self.assertLess(self.seconds_until_still(), FALLEN)
        self.assertFalse(order.result().ok)
        self.assertEqual(self.order("turn", "90")[0], 1)

    def test_a_jolt_is_no_fall(self) -> None:
        order = self.roll("drive", "200")
        self.world.tipped = True
        time.sleep(JOLT)
        self.world.tipped = False
        self.assertTrue(order.result().ok)
        self.assertAlmostEqual(self.world.travelled, 200.0, delta=3.0)

    def test_stop_ends_the_motion_and_the_order(self) -> None:
        for command, argument in (("drive", "300"), ("turn", "-180"), ("go-home", "")):
            with self.subTest(command=command):
                order = self.roll(command, argument)
                begin = time.perf_counter()
                stop = self.order_in_background("stop", "")
                self.wait_for(lambda: not self.world.rolling)
                self.assertLess(time.perf_counter() - begin, SOON)
                self.assertTrue(stop.result().ok)
                self.assertFalse(order.result().ok)
                self.assertFalse(self.world.rolling)

    def test_a_stop_gets_through_when_packets_are_lost(self) -> None:
        self.roll("drive", "300")
        self.cozmo.cable.lose = 3
        self.order_in_background("stop", "")
        self.wait_within(2 * SOON, lambda: not self.world.rolling)
        self.assertEqual(self.cozmo.cable.lose, 0)

    def test_a_cut_connection_ends_the_motion_and_the_robot_is_found_again(self) -> None:
        order = self.roll("drive", "500")
        self.cozmo.cut()
        self.wait_within(limits.LINK_SILENCE + 0.4, lambda: self.robot.guard.halted.is_set())
        self.assertLess(self.seconds_until_still(), 2.0)
        self.assertLess(self.world.travelled, limits.STEP_MM + 5)
        self.assertFalse(order.result().ok)
        self.wait_for(lambda: self.robot is None)
        self.assertEqual(self.order("status")[0], 1)
        self.cozmo.wake()
        self.wait_for(lambda: self.robot is not None)
        self.assertEqual(self.order("status")[0], 0)

    def test_blocked_wheels_end_the_order(self) -> None:
        self.change(motion, "SPARE_SECONDS", 0.2)
        self.world.held = True
        self.assertEqual(self.order("drive", "50")[0], 1)
        self.wait_for(lambda: not self.world.rolling)


class TestCaps(Household):
    def test_speed_and_distance(self) -> None:
        for order in (("drive", "501"), ("drive", "-501"), ("turn", "181"), ("turn", "-181")):
            with self.subTest(order=order):
                self.assertEqual(self.order(*order)[0], 1)
        self.assertEqual(self.world.travelled, 0.0)
        self.assertEqual(self.order("drive", "500")[0], 0)
        self.assertLessEqual(self.world.travelled, 505.0)
        self.assertLessEqual(self.world.fastest, limits.MAX_SPEED)
        turned = self.world.turned
        self.assertEqual(self.order("turn", "-180")[0], 0)
        self.assertAlmostEqual(self.world.turned - turned, 3.14, delta=0.15)

    def test_it_backs_up_over_known_ground_only(self) -> None:
        self.assertEqual(self.order("drive", "-50")[0], 1)
        self.assertEqual(self.order("turn", "90")[0], 1)
        self.assertEqual(self.order("drive", "50")[0], 1)
        self.leave_charger()
        self.assertEqual(self.order("drive", "-101")[0], 1)
        self.assertEqual(self.order("drive", "-60")[0], 0)
        self.assertEqual(self.order("drive", "-60")[0], 1)
        self.assertEqual(self.order("drive", "50")[0], 0)
        self.assertEqual(self.order("turn", "90")[0], 0)
        self.assertEqual(self.order("drive", "-30")[0], 1)

    def assert_forgets_the_ground(self, change: Callable[[], None]) -> None:
        self.leave_charger()
        change()
        self.wait_for(lambda: self.robot.motion.known_behind == 0.0)
        self.assertEqual(self.order("drive", "-50")[0], 1)
        self.assertEqual(self.order("drive", "100")[0], 0)

    def test_a_push_or_a_minute_makes_the_ground_unknown(self) -> None:
        self.assert_forgets_the_ground(lambda: self.cozmo.push(-60.0, 0.0, noticed=True))
        self.change(limits, "GROUND_SECONDS", 0.0)
        self.assertEqual(self.order("drive", "-50")[0], 1)
        self.change(limits, "GROUND_SECONDS", 1.0)
        time.sleep(1.0)
        self.assertEqual(self.order("drive", "2")[0], 0)
        self.assertEqual(self.order("drive", "-50")[0], 1)
        self.change(limits, "GROUND_SECONDS", 60.0)
        self.assertEqual(self.order("drive", "-50")[0], 0)

    def test_a_push_on_the_way_makes_the_ground_unknown(self) -> None:
        self.leave_charger()
        self.roll("drive", "300")
        self.cozmo.push(-60.0, 0.0, noticed=True)
        self.wait_for(lambda: self.robot.motion.known_behind == 0.0)
        self.assertEqual(self.order("stop")[0], 0)
        self.assertEqual(self.order("drive", "-60")[0], 1)

    def test_a_push_ends_the_way_back(self) -> None:
        self.leave_charger()
        self.roll("drive", "-60")
        self.cozmo.push(-60.0, 0.0, noticed=True)
        self.wait_within(SOON, lambda: not self.world.rolling)

    def test_known_ground_lies_behind_it_only(self) -> None:
        self.assert_forgets_the_ground(lambda: self.world.place(self.world.x, self.world.y, 20.0))
        for _ in range(3):
            self.assertEqual(self.order("turn", "2")[0], 0)
            self.hear_where_it_stands()
            self.assertEqual(self.order("drive", "2")[0], 0)
        self.assertEqual(self.order("drive", "-50")[0], 1)

    def test_the_guard_refuses_what_is_over_a_limit(self) -> None:
        guard = self.robot.guard
        with self.assertRaises(Halted), guard.driving(500.0, 0.0):
            guard.line((0.0, 0.0), (300.0, 0.0), 60.0, 1)
        guard.begin()
        with guard.driving(500.0, 0.0):
            guard.line((0.0, 0.0), (60.0, 0.0), 200.0, 2)
            self.wait_for(lambda: self.world.rolling)
            self.wait_for(lambda: not self.world.rolling)
        self.assertLessEqual(self.world.fastest, limits.MAX_SPEED)


class TestLeaving(Household):
    def test_it_does_not_leave_the_charger_over_an_edge(self) -> None:
        self.world.size = (200.0, 700.0)
        self.assertEqual(self.order("drive", "200")[0], 1)
        self.assertFalse(self.world.fell)

    def test_it_sees_an_edge_after_it_slid_off_the_ramp(self) -> None:
        self.stop_on_the_ramp()
        self.cozmo.push(self.world.size[0] - 20.0 - self.world.x, 0.0, noticed=False)
        travelled = self.world.travelled
        self.wait_for(lambda: not self.robot.leaning)
        for order in (("drive", "100"), ("go-home", "")):
            with self.subTest(order=order):
                self.assertEqual(self.order(*order)[0], 1)
        self.assertEqual(self.world.travelled, travelled)

    def test_a_lift_on_the_way_down_ends_the_motion(self) -> None:
        self.roll("drive", "200")
        self.assertTrue(self.robot.guard.blind)
        self.cozmo.lift()
        self.wait_within(SOON, lambda: not self.world.rolling)


class TestQuietHours(Household):
    quiet = True

    def test_no_sound_and_no_driving(self) -> None:
        self.put(450.0, 350.0, 0.0)
        for order in (("say", "Good night"), ("drive", "100"), ("turn", "90"), ("go-home",)):
            with self.subTest(order=order):
                self.assertEqual(self.order(*order)[0], 1)
        self.assertEqual(self.order("face", "sleepy")[0], 0)
        self.assertEqual(self.gateway.asked, [])
        self.assertEqual(bytes(self.cozmo.sound), b"")
        self.assertEqual(self.world.travelled + self.world.turned, 0.0)


class TestQuietHoursBegin(Household):
    def test_a_running_order_ends(self) -> None:
        order = self.roll("drive", "500")
        self.change(house.House, "quiet", lambda _: True)
        self.assertFalse(order.result().ok)
        self.wait_within(SOON, lambda: not self.world.rolling)
        self.assertLess(self.world.travelled, 200.0)

    def test_a_docking_that_has_begun_is_finished(self) -> None:
        self.leave_charger()
        order = self.order_in_background("go-home", "")
        self.wait_for(self.docks)
        self.change(house.House, "quiet", lambda _: True)
        answer = order.result()
        self.assertTrue(answer.ok, answer.sentence)
        self.assertTrue(self.world.on_charger)
        self.assertEqual(self.order("drive", "200")[0], 1)
        self.assertTrue(self.world.on_charger)

    def test_no_second_docking_follows_one_that_failed(self) -> None:
        self.leave_charger()
        order = self.order_in_background("go-home", "")
        self.wait_for(self.docks)
        self.change(house.House, "quiet", lambda _: True)
        travelled = self.world.travelled
        self.world.charger = Charger(5000.0, 350.0, 0.0)
        self.assertFalse(order.result().ok)
        self.assertLess(self.world.travelled - travelled, limits.STEP_MM + 5.0)
        self.assertFalse(self.world.rolling)

    def test_no_new_docking_begins(self) -> None:
        guard = self.robot.guard
        guard.begin()
        self.change(house.House, "quiet", lambda _: True)
        with self.assertRaises(Halted), guard.docking():
            self.fail("the docking began")

    def test_the_search_for_the_charger_ends(self) -> None:
        self.put(380.0, 330.0, 150.0)
        order = self.roll("go-home", "")
        self.change(house.House, "quiet", lambda _: True)
        self.wait_within(SOON, lambda: not self.world.rolling)
        self.assertFalse(order.result().ok or self.world.on_charger)


class TestLowBattery(Household):
    def test_it_goes_home_and_stop_still_wins(self) -> None:
        self.change(limits, "BATTERY_WINDOW", 1.0)
        self.change(limits, "BATTERY_READINGS", 3)
        self.change(limits, "BATTERY_PAUSE", 0.05)
        self.leave_charger()
        self.cozmo.voltage = 3.6
        self.wait_for(lambda: self.world.rolling)
        self.assertEqual(self.order("stop")[0], 0)
        self.assertEqual(self.order("drive", "50")[0], 1)
        self.assertFalse(self.world.rolling)
        self.assertEqual(self.order("face", "sad")[0], 0)
        self.change(limits, "HOME_PAUSE", 1.0)
        self.assertEqual(self.order("stop")[0], 0)
        self.wait_within(60.0, lambda: self.world.on_charger)

    def test_a_stop_ends_the_way_home_that_has_not_begun(self) -> None:
        orders = self.service.orders
        self.change(battery.Battery, "wants_home", True)
        self.wait_for(lambda: orders.claim_way_home())
        self.assertEqual(self.order("stop")[0], 0)
        self.assertFalse(orders.carry_out("go-home", "").ok)
        self.assertEqual(self.world.travelled + self.world.turned, 0.0)
