import time
import unittest

from walle_cozmo import service
from walle_cozmo.body import stick

from ._household import Household

BETWEEN_TWO_SEARCHES = service.SLEEP_SECONDS
ASKING = 1.0


class TestSearch(Household):
    awake = False

    def start_service(self, quiet: tuple[str, str]) -> None:
        self.change(service, "WAKE_SECONDS", ASKING)
        self.change(service, "SLEEP_SECONDS", BETWEEN_TWO_SEARCHES)
        super().start_service(quiet)
        self.wait_for(lambda: self.cozmo.cable.knocks)

    def test_a_sleeping_cozmo_is_left_in_peace(self) -> None:
        time.sleep(ASKING + 6.0)
        self.assertEqual(self.cozmo.cable.knocks, 1)

    def test_it_asks_without_a_pause_while_the_wifi_is_joined(self) -> None:
        stick.STATE.write_text("joined\n", encoding="utf-8")
        for knocks in (2, 3):
            self.wait_within(ASKING + 2.0, lambda: self.cozmo.cable.knocks >= knocks)
        self.cozmo.wake()
        self.wait_for(lambda: self.robot is not None)


if __name__ == "__main__":
    unittest.main()
