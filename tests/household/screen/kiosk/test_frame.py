from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from scripts.household.screen import control
from scripts.household.screen.kiosk.frame import Framer
from tests.household.screen import _bench as bench

IDLE = {"state": "idle", "since": "", "by": ""}
GUEST = {"state": "guest", "since": "2026-01-01T10:00:00Z", "by": "ears"}
LEFT = {"state": "idle", "since": "2026-01-01T12:00:00Z", "by": "ears"}


class BlankRule(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.box = bench.box(Path(scratch.name), {"SCREEN_IDLE_SECONDS": "600"})
        self.now = 10000.0
        self.framer = Framer(self.box, lambda: self.now)
        self.on = control.first(self.now)

    def frame(self, state: dict[str, str]) -> dict[str, object]:
        return self.framer.frame(self.on, state)

    def test_face_goes_black_after_the_idle_time_without_news(self) -> None:
        self.assertFalse(self.frame(IDLE)["blank"])
        self.now += 599
        self.assertFalse(self.frame(IDLE)["blank"])
        self.now += 1
        self.assertTrue(self.frame(IDLE)["blank"])

    def test_new_state_is_news(self) -> None:
        self.frame(IDLE)
        self.now += 700
        self.assertTrue(self.frame(IDLE)["blank"])
        listening = {"state": "listening", "since": "a", "by": "ears"}
        self.assertFalse(self.frame(listening)["blank"])
        self.now += 599
        self.assertFalse(self.frame(listening)["blank"])

    def test_same_state_with_a_new_since_is_news(self) -> None:
        self.frame({"state": "idle", "since": "a", "by": "ears"})
        self.now += 700
        self.assertFalse(self.frame({"state": "idle", "since": "b", "by": "ears"})["blank"])

    def test_command_is_news(self) -> None:
        self.frame(IDLE)
        self.now += 700
        self.on = replace(self.on, news=self.now)
        self.assertFalse(self.frame(IDLE)["blank"])

    def test_every_state_goes_black_alike(self) -> None:
        for name in ("listening", "muted", "guest", "hot"):
            with self.subTest(state=name):
                state = {"state": name, "since": name, "by": "x"}
                self.assertFalse(self.frame(state)["blank"])
                self.now += 600
                self.assertTrue(self.frame(state)["blank"])

    def test_photos_never_go_black(self) -> None:
        self.on = replace(self.on, show="photos")
        self.frame(IDLE)
        self.now += 86400
        self.assertFalse(self.frame(IDLE)["blank"])

    def test_guest_mode_takes_running_photos_off_and_gives_them_back_afterwards(self) -> None:
        self.on = replace(self.on, show="photos")
        self.assertEqual(self.frame(IDLE)["show"], "photos")
        self.assertEqual((self.frame(GUEST)["show"], self.frame(GUEST)["state"]), ("face", "guest"))
        self.assertEqual(self.frame(LEFT)["show"], "photos")

    def test_visit_lasts_until_a_state_says_that_the_guests_left(self) -> None:
        self.on = replace(self.on, show="photos")
        self.frame(GUEST)
        for word in ("hot", "speaking", "thinking"):
            with self.subTest(word=word):
                seen = self.frame({"state": word, "since": "2026-01-01T11:00:00Z", "by": "other"})
                self.assertEqual((seen["show"], seen["state"]), ("face", word))
        self.assertEqual(self.frame(IDLE)["show"], "face")
        for word in ("idle", "listening", "muted"):
            with self.subTest(word=word):
                self.frame(GUEST)
                self.assertEqual(self.frame({"state": word, "since": "2026-01-01T12:00:00Z", "by": "ears"})["show"], "photos")

    def test_photos_released_for_a_visit_stay_on_while_the_state_names_something_else(self) -> None:
        self.on = replace(self.on, show="photos", guests=GUEST["since"])
        self.frame(GUEST)
        self.assertEqual(self.frame({"state": "hot", "since": "2026-01-01T11:00:00Z", "by": "other"})["show"], "photos")

    def test_visit_that_began_under_another_picture_counts_too(self) -> None:
        self.frame(GUEST)
        self.on = replace(self.on, show="photos")
        self.assertEqual(self.frame({"state": "hot", "since": "2026-01-01T11:00:00Z", "by": "other"})["show"], "face")

    def test_no_visit_was_seen_so_no_state_hides_the_photos(self) -> None:
        self.on = replace(self.on, show="photos")
        for state in (IDLE, LEFT, {"state": "hot", "since": "2026-01-01T11:00:00Z", "by": "other"}):
            with self.subTest(state=state):
                self.assertEqual(self.frame(state)["show"], "photos")

    def test_kiosk_that_starts_in_the_middle_of_something_takes_guests_for_there(self) -> None:
        self.on = replace(self.on, show="photos")
        for word in ("hot", "speaking", "thinking"):
            with self.subTest(word=word):
                fresh = Framer(self.box, lambda: self.now)
                self.assertEqual(fresh.frame(self.on, {"state": word, "since": "2026-01-01T11:00:00Z", "by": "other"})["show"], "face")
                self.assertEqual(fresh.frame(self.on, LEFT)["show"], "photos")

    def test_photos_asked_for_during_this_guest_visit_show(self) -> None:
        self.on = replace(self.on, show="photos", guests=GUEST["since"])
        self.assertEqual(self.frame(GUEST)["show"], "photos")
        later = {**GUEST, "since": "2026-03-03T10:00:00Z"}
        self.assertEqual(self.frame(later)["show"], "face")

    def test_guest_visit_without_a_start_never_shows_photos(self) -> None:
        self.on = replace(self.on, show="photos", guests="")
        self.assertEqual(self.frame({**GUEST, "since": ""})["show"], "face")

    def test_guest_mode_changes_no_other_picture(self) -> None:
        for word in ("face", "films", "games", "off"):
            with self.subTest(word=word):
                self.on = replace(self.on, show=word)
                self.assertEqual(self.frame(GUEST)["show"], word)

    def test_alarm_lights_the_face_during_off_until_its_time(self) -> None:
        self.on = control.with_card(replace(self.on, show="off"), "Leave the house", "fire", self.now + 120)
        shown = self.frame(IDLE)
        self.assertEqual((shown["show"], shown["alarm"], shown["blank"]), ("face", "fire", False))
        self.now += 120
        self.assertEqual(self.frame(IDLE)["show"], "off")

    def test_films_and_games_are_left_alone(self) -> None:
        for show in control.REMOTE:
            with self.subTest(show=show):
                self.on = replace(self.on, show=show)
                self.frame(IDLE)
                self.now += 86400
                self.assertFalse(self.frame(IDLE)["blank"])

    def test_card_shows_until_its_time_and_keeps_the_face_lit(self) -> None:
        self.frame(IDLE)
        self.now += 700
        self.on = control.with_card(self.on, "Hello", "", self.now + 12)
        shown = self.frame(IDLE)
        self.assertEqual((shown["card"], shown["blank"]), ("Hello", False))
        self.now += 12
        self.assertEqual(self.frame(IDLE)["card"], "")

    def test_alarm_shows_only_with_its_card(self) -> None:
        self.on = control.with_card(self.on, "Smoke in the kitchen", "smoke", self.now + 12)
        self.assertEqual(self.frame(IDLE)["alarm"], "smoke")
        self.now += 12
        self.assertEqual(self.frame(IDLE)["alarm"], "")

    def test_frame_carries_picture_state_and_photo_time(self) -> None:
        self.on = replace(self.on, show="photos")
        self.frame(LEFT)
        shown = self.frame({"state": "speaking", "since": "a", "by": "voice"})
        self.assertEqual((shown["show"], shown["state"], shown["photo_seconds"]), ("photos", "speaking", self.box.photo_seconds))


if __name__ == "__main__":
    unittest.main()
