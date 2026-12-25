import json
import time
from collections.abc import Callable
from functools import partial

from walle_cozmo.answers import Reason
from walle_cozmo.seat.web import document

from .test_page import MENU, RIGHT, SECOND, PageHousehold

LATE = 0.25
UNTIL_FLOOR_IS_SAID = 1.1


class TestHands(PageHousehold):
    def stands_soon(self) -> None:
        self.assertLess(self.seconds_until_still(), SECOND)
        time.sleep(0.5)
        self.assertFalse(self.world.rolling)

    def middle(self, chosen: str) -> tuple[float, float]:
        box = self.page.locator(chosen).bounding_box()
        return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    @staticmethod
    def refuse(status: int, route: object) -> None:
        route.fulfill(status=status, body="<html>")

    def slow(self, path: str, answer: Callable) -> None:
        self.page.route(f"**{path}", answer)
        self.addCleanup(self.page.unroute, f"**{path}")

    def test_a_step_button_ends_when_the_mouse_lets_go_somewhere_else(self) -> None:
        self.sit("On the floor")
        self.page.locator("[data-step=left]").scroll_into_view_if_needed()
        x, y = self.middle("[data-step=left]")
        self.page.mouse.move(x, y)
        self.page.mouse.down()
        self.until_it_rolls()
        self.page.mouse.move(x, y - 120)
        self.page.mouse.up()
        self.stands_soon()

    def test_the_right_mouse_button_moves_nothing(self) -> None:
        self.sit("On the floor")
        for chosen in ("[data-step=left]", "#pad-drive"):
            with self.subTest(chosen):
                self.page.locator(chosen).scroll_into_view_if_needed()
                x, y = self.middle(chosen)
                self.page.mouse.move(x, y)
                self.page.mouse.down(button="right")
                self.page.mouse.move(x + 40, y)
                time.sleep(0.5)
                self.assertFalse(self.world.rolling)
                self.page.mouse.up(button="right")

    def test_a_menu_over_the_page_lets_go_of_a_held_key(self) -> None:
        self.sit("On the floor")
        for swallowed in ("contextmenu", "blur"):
            with self.subTest(swallowed):
                self.page.keyboard.down("d")
                self.until_it_rolls()
                self.page.evaluate("(name) => document.body.dispatchEvent(new Event(name, {bubbles: true}))", swallowed)
                self.stands_soon()
                self.page.keyboard.down("d")
                time.sleep(0.5)
                self.assertFalse(self.world.rolling)
                self.page.keyboard.up("d")

    def test_floor_is_said_once_and_not_after_a_lift(self) -> None:
        said = []

        def late(route: object) -> None:
            said.append(json.loads(route.request.post_data))
            if len(said) == 1:
                self.cozmo.lift()
                self.wait_for(lambda: self.robot.lifted)
            time.sleep(LATE if len(said) > 1 else UNTIL_FLOOR_IS_SAID)
            route.continue_()

        self.plug_in()
        self.tap(MENU)
        self.page.locator("#place").wait_for(state="visible")
        self.page.evaluate(f"button({RIGHT}, true)")
        self.slow("/wish", late)
        self.page.locator("#place").wait_for(state="hidden")
        self.page.evaluate(f"button({RIGHT}, false)")
        self.cozmo.put_down(450.0, 350.0, 180.0)
        self.page.locator("#place").wait_for(state="visible")
        self.assertEqual(self.places(said), 0)
        self.page.evaluate(f"button({RIGHT}, true)")
        self.page.locator("#place").wait_for(state="hidden")
        self.page.evaluate(f"button({RIGHT}, false)")
        self.assertEqual(self.places(said), 1)

    @staticmethod
    def places(said: list[dict]) -> int:
        return sum("place" in message for message in said)

    def test_a_click_that_waited_for_a_stalled_wifi_does_nothing(self) -> None:
        self.sit("On the floor")
        self.page.evaluate("clickWhileStalled('[data-action=sound]', 1200)")
        time.sleep(2.0)
        self.assertFalse(any(self.cozmo.sound))
        self.page.get_by_role("button", name="Make a sound").click()
        self.wait_for(lambda: len(self.cozmo.sound) > 1000)

    def test_the_screen_stays_on_after_another_app_was_in_front(self) -> None:
        self.page.evaluate("countLocks()")
        self.sit("On the floor")
        self.assertEqual(self.page.evaluate("locks"), 1)
        for hidden, locks in ((True, 1), (False, 2)):
            self.page.evaluate("(hidden) => putAside(hidden)", hidden)
            self.assertEqual(self.page.evaluate("locks"), locks)

    def test_a_second_controller_does_not_take_over_a_pressed_stick(self) -> None:
        self.plug_in()
        self.sit("On the floor")
        self.stick(0.0, -1.0, 0.0)
        self.until_it_rolls()
        self.page.evaluate("pad = {...pad, index: 1}")
        self.stands_soon()
        self.stick(0.0, 0.0, 0.0)
        time.sleep(0.2)
        self.stick(0.0, -1.0, 0.0)
        self.until_it_rolls()

    def test_a_seat_that_is_refused_says_why(self) -> None:
        self.assertTrue(self.service.orders.take_seat() is None)
        self.addCleanup(self.service.orders.free_seat)
        self.page.get_by_role("button", name="Drive Cozmo").click()
        self.wait_text("status", "still busy")

    def test_a_stop_that_does_not_arrive_is_tried_again_and_then_said(self) -> None:
        asked = []

        def broken(route: object) -> None:
            asked.append(time.monotonic())
            self.refuse(502, route)

        self.slow("/stop", broken)
        self.page.get_by_role("button", name="Stop", exact=True).click()
        self.wait_text("status", "did not work")
        self.wait_for(lambda: self.page.evaluate("1") and len(asked) == 4)

    def test_a_stop_after_which_the_wheels_still_turn_is_said(self) -> None:
        self.slow("/stop", lambda route: route.fulfill(json={"ok": False, "sentence": "the wheels still turn"}))
        self.page.get_by_role("button", name="Stop", exact=True).click()
        self.wait_text("status", "did not work")

    def test_the_page_has_a_text_for_every_reason_to_stop(self) -> None:
        reasons = [reason.name.lower() for reason in Reason]
        words = (document.FOLDER / "words.js").read_text(encoding="utf-8")
        for language in ("en", "de"):
            with self.subTest(language):
                texts = self.page.evaluate(f"(language) => {{ {words} return WORDS[language].stopped; }}", language)
                self.assertEqual([name for name in reasons if not texts.get(name)], [])

    def test_the_page_tells_a_lost_login_from_a_lost_wifi(self) -> None:
        for status, text in ((401, "log in"), (502, "program does not answer")):
            with self.subTest(status):
                self.slow("/state", partial(self.refuse, status))
                self.wait_text("status", text)

    def test_a_finished_sentence_leaves_the_next_one_alone(self) -> None:
        self.sit("On the floor")
        self.page.locator("#say-text").fill("one")
        self.page.locator("#say-send").click()
        self.page.locator("#say-text").fill("two")
        self.wait_text("done", "worked")
        self.assertEqual(self.page.locator("#say-text").input_value(), "two")
        self.page.locator("#language").click()
        time.sleep(0.4)
        self.assertEqual(self.page.locator("#say-text").input_value(), "two")

    def test_the_focus_stays_near_the_question(self) -> None:
        self.page.locator("#seat:enabled").focus()
        self.page.keyboard.press("Enter")
        self.page.locator("#place-floor").wait_for()
        self.page.locator("#place-floor").focus()
        self.page.keyboard.press("Enter")
        self.page.locator("#where:focus").wait_for()
