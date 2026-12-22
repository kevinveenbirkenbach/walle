import math
from unittest import mock

from pycozmo import charger_handling

from .household import Household


class TestHome(Household):
    def test_it_finds_its_charger_from_somewhere_else(self) -> None:
        self.put(340.0, 340.0, 120.0)
        self.assertIsNone(self.robot.charger.pose)
        code, sentence, _ = self.order("go-home")
        self.assertEqual(code, 0, sentence)
        self.assertTrue(self.world.on_charger)
        self.assertFalse(self.world.fell or self.world.rolling)
        self.wait_for(lambda: not self.cozmo.streaming)
        self.assertEqual(self.order("go-home")[0], 0)

    def test_it_gives_up_after_three_tries_and_never_falls(self) -> None:
        self.world.charger_hidden = True
        self.world.firmware_stops_at_edge = False
        self.put(780.0, 350.0, 0.0)
        self.change(charger_handling, "SEARCH_STEP", math.radians(180.0))
        with mock.patch.object(
            charger_handling, "find_charger", wraps=charger_handling.find_charger
        ) as search:
            code, sentence, _ = self.order("go-home")
        self.assertEqual(code, 1)
        self.assertEqual(search.call_count, 3)
        self.assertRegex(sentence, r"[0-9]+ cm")
        self.assertFalse(self.world.fell or self.world.rolling)
        self.assertEqual(self.order("status")[0], 0)

    def test_it_keeps_its_camera_off_while_guests_are_here(self) -> None:
        self.leave_charger()
        self.set_state("guest")
        self.assertEqual(self.order("go-home")[0], 1)
        self.assertEqual(self.cozmo.pictures, 0)
        self.assertFalse(self.world.on_charger or self.world.rolling)
        along, left = self.world.charger.seen_from(self.world.x, self.world.y)
        self.assertAlmostEqual(along, charger_handling.PREDOCK_DISTANCE, delta=25.0)
        self.assertAlmostEqual(left, 0.0, delta=25.0)

    def test_guests_who_come_on_the_way_end_the_search(self) -> None:
        self.put(420.0, 300.0, 120.0)
        order = self.roll("go-home", "")
        self.wait_for(lambda: self.cozmo.streaming)
        self.set_state("guest")
        self.assertLess(self.wait_for(lambda: not self.cozmo.streaming), 0.5)
        self.wait_for(lambda: order.answer is not None, 6.0)
        self.assertFalse(order.answer.ok)
        self.assertFalse(self.cozmo.streaming)
