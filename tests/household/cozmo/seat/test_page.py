import time
import unittest
from functools import partial

from PIL import Image
from pycozmo import robot as body

from ._web import STUBS, WebHousehold

try:
    from playwright import sync_api
except ImportError:
    sync_api = None

SECOND = 1.0
SOON = 0.3
HOME_SECONDS = 100.0
BROKEN_NETWORK = "Failed to load resource"
PHONE = {"width": 844, "height": 390}
A, B, X, LB, RB, RT, VIEW, MENU, UP, LEFT, RIGHT = 0, 1, 2, 4, 5, 7, 8, 9, 12, 14, 15


@unittest.skipIf(sync_api is None, "playwright is not installed")
class PageHousehold(WebHousehold):
    language = "en-US"
    touch = False

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        playwright = cls.enterClassContext(sync_api.sync_playwright())
        cls.browser = playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self) -> None:
        super().setUp()
        self.put(450.0, 350.0, 180.0)
        self.context = self.browser.new_context(viewport=PHONE, locale=self.language, has_touch=self.touch)
        self.addCleanup(self.context.close)
        self.context.set_default_timeout(8000)
        for name in ("controller.js", "page.js"):
            self.context.add_init_script(path=STUBS / name)
        self.page = self.context.new_page()
        self.complaints: list[str] = []
        self.asked: list[str] = []
        self.page.on("console", lambda message: self.complaints.append(message.text))
        self.page.on("pageerror", lambda error: self.complaints.append(str(error)))
        self.page.on("request", lambda request: self.asked.append(request.url))
        self.page.goto(f"http://{self.host}/")

    def tearDown(self) -> None:
        self.context.cookies()
        self.assertEqual([one for one in self.complaints if not one.startswith(BROKEN_NETWORK)], [])
        super().tearDown()

    def wait_text(self, name: str, text: str) -> None:
        self.page.locator(f"#{name}", has_text=text).wait_for()

    def plug_in(self) -> None:
        self.page.evaluate("plugged = true")
        self.wait_text("controller", "is connected")

    def tap(self, button: int) -> None:
        self.page.evaluate("(at) => tap(at)", button)

    def stick(self, x: float, y: float, look: float) -> None:
        self.page.evaluate("([x, y, look]) => stick(x, y, look)", [x, y, look])

    def sit(self, place: str) -> None:
        self.page.get_by_role("button", name="Drive Cozmo").click()
        self.page.get_by_role("button", name=place).click()
        self.page.locator("#place").wait_for(state="hidden")

    def text(self, name: str) -> str:
        return self.page.locator(f"#{name}").inner_text()


class TestController(PageHousehold):
    def test_the_sticks_drive_with_a_dead_zone_and_b_stops(self) -> None:
        self.plug_in()
        self.tap(MENU)
        self.page.locator("#place").wait_for(state="visible")
        self.tap(RIGHT)
        time.sleep(0.3)
        self.assertEqual(self.service.seat.state(None).get("place", ""), "")
        self.page.evaluate(f"button({RIGHT}, true)")
        self.page.locator("#place").wait_for(state="hidden")
        self.page.evaluate(f"button({RIGHT}, false)")
        self.wait_text("where", "On the floor")
        self.stick(0.1, -0.1, 0.1)
        time.sleep(0.6)
        self.assertEqual(self.world.travelled + self.world.turned, 0.0)
        self.stick(0.0, -1.0, 0.0)
        self.wait_within(SECOND, lambda: self.world.speed > 55.0)
        self.stick(1.0, 0.0, 0.0)
        self.wait_within(SECOND, lambda: self.world.spin < -1.4 and self.world.speed == 0.0)
        begin = time.monotonic()
        self.tap(B)
        self.seconds_until_still()
        self.assertLess(time.monotonic() - begin, SOON + 0.1)
        time.sleep(1.5)
        self.assertFalse(self.world.rolling)
        self.assertIn("Let go of the stick", self.text("notice"))
        self.stick(0.0, 0.0, 0.0)
        time.sleep(0.4)
        self.stick(0.0, 1.0, 0.0)
        self.wait_within(SECOND, lambda: self.world.speed < -55.0)
        self.tap(MENU)
        self.assertLess(self.seconds_until_still(), SECOND)
        self.wait_for(lambda: self.order("face", "happy")[0] == 0)

    def test_a_little_stick_is_a_little_speed(self) -> None:
        self.plug_in()
        self.sit("On the floor")
        speeds = []
        for far in (0.4, 0.6, 0.8, 1.0):
            self.stick(0.0, -far, 0.0)
            time.sleep(0.7)
            speeds.append(self.world.speed)
        self.assertEqual(speeds, sorted(speeds))
        self.assertLess(speeds[1], 30.0)
        self.assertAlmostEqual(speeds[-1], 60.0, delta=0.5)

    def test_a_controller_that_is_gone_ends_the_motion(self) -> None:
        self.plug_in()
        self.sit("On the floor")
        self.stick(0.3, -1.0, 0.0)
        self.until_it_rolls()
        time.sleep(0.4)
        self.page.evaluate("plugged = false; dispatchEvent(new Event('gamepaddisconnected'))")
        self.assertLess(self.seconds_until_still(), SECOND)
        time.sleep(0.5)
        self.assertFalse(self.world.rolling)
        self.assertIn("The controller is gone", self.text("controller"))
        self.page.evaluate("plugged = true")
        self.wait_text("controller", "is connected")
        time.sleep(0.6)
        self.assertFalse(self.world.rolling, "a stick that was held while it came back drove at once")
        self.stick(0.0, 0.0, 0.0)
        time.sleep(0.3)
        self.stick(0.0, -1.0, 0.0)
        self.until_it_rolls()

    def test_a_controller_that_says_nothing_new_does_not_drive_for_long(self) -> None:
        self.plug_in()
        self.sit("On the floor")
        self.stick(0.3, -1.0, 0.0)
        self.until_it_rolls()
        self.page.evaluate("dead = true")
        time.sleep(4.0)
        self.assertTrue(self.world.rolling)
        time.sleep(5.0)
        self.assertFalse(self.world.rolling)
        self.wait_text("controller", "nothing new")

    def test_the_other_buttons(self) -> None:
        self.plug_in()
        self.sit("On the floor")
        self.stick(0.0, 0.0, -1.0)
        self.wait_for(lambda: self.cozmo.head.value > 0.4)
        self.stick(0.0, 0.0, 0.0)
        self.page.evaluate(f"button({RB}, true)")
        self.wait_for(lambda: self.cozmo.lift_height > body.MIN_LIFT_HEIGHT.mm + 15.0)
        self.page.evaluate(f"button({RB}, false); button({LB}, true)")
        self.wait_for(lambda: self.cozmo.lift_height < body.MIN_LIFT_HEIGHT.mm + 2.0)
        self.page.evaluate(f"button({LB}, false)")
        self.page.get_by_role("button", name="Camera").click()
        for button, face in ((A, "happy"), (UP, "sad"), (LEFT, "love"), (RIGHT, "surprised")):
            self.tap(button)
            self.wait_for(partial(self.shows, face))
        self.tap(X)
        self.wait_for(lambda: len(self.cozmo.sound) > 1000)
        self.tap(VIEW)
        self.until_it_rolls()
        self.wait_text("explore", "Stop exploring")
        self.stick(1.0, 0.0, 0.0)
        self.wait_text("explore", "Explore alone")
        self.stick(0.0, 0.0, 0.0)
        self.assertLess(self.seconds_until_still(), SECOND)

    def test_a_controller_with_an_unknown_order_of_buttons_moves_nothing(self) -> None:
        self.sit("On the floor")
        self.page.evaluate("pad.mapping = ''; plugged = true; stick(0, -1, 0)")
        time.sleep(1.0)
        self.assertEqual(self.world.travelled, 0.0)
        self.assertIn("does not know", self.text("controller"))


class TestPageGoes(PageHousehold):
    def setUp(self) -> None:
        super().setUp()
        self.plug_in()
        self.sit("On the floor")
        self.stick(0.5, -1.0, 0.0)
        self.until_it_rolls()
        time.sleep(0.4)

    def stands_still(self) -> None:
        self.assertLess(self.seconds_until_still(), SECOND)
        time.sleep(0.6)
        self.assertFalse(self.world.rolling)

    def test_a_page_in_the_background_drives_nothing_and_shows_nothing(self) -> None:
        self.page.evaluate("putAside(true)")
        self.stands_still()
        self.wait_for(lambda: not self.cozmo.streaming)

    def test_a_closed_page_gives_the_seat_back(self) -> None:
        self.page.close()
        self.stands_still()
        self.wait_within(3 * SECOND, lambda: self.order("face", "happy")[0] == 0)

    def test_a_cut_network_ends_the_motion_and_the_page_says_so(self) -> None:
        self.context.set_offline(True)
        self.stands_still()
        self.wait_text("status", "cannot reach")
        self.context.set_offline(False)
        self.stick(0.0, 0.0, 0.0)
        self.wait_text("status", "You drive")

    def test_a_killed_web_service_ends_the_motion(self) -> None:
        self.web.kill()
        self.stands_still()


class TestWithoutController(PageHousehold):
    touch = True

    def finger(self, kind: str, *places: tuple[float, float]) -> None:
        points = [{"x": x, "y": y, "id": number} for number, (x, y) in enumerate(places)]
        self.touches.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})

    def middle(self, name: str) -> tuple[float, float]:
        box = self.page.locator(f"#{name}").bounding_box()
        return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    def test_two_thumbs_drive_and_look(self) -> None:
        self.sit("On the floor")
        self.touches = self.context.new_cdp_session(self.page)
        (x, y), (u, v) = self.middle("pad-drive"), self.middle("pad-head")
        self.finger("touchStart", (x, y), (u, v))
        self.finger("touchMove", (x, y - 90), (u, v - 60))
        self.wait_for(lambda: self.world.speed > 55.0)
        self.wait_for(lambda: self.cozmo.head.value > 0.3)
        self.finger("touchMove", (x + 90, y), (u, v))
        self.wait_for(lambda: self.world.spin < -1.4)
        self.finger("touchEnd")
        self.assertLess(self.seconds_until_still(), SOON)

    def test_a_finger_that_the_system_takes_away_ends_the_motion(self) -> None:
        self.sit("On the floor")
        self.touches = self.context.new_cdp_session(self.page)
        x, y = self.middle("pad-drive")
        self.finger("touchStart", (x, y))
        self.finger("touchMove", (x, y - 90))
        self.until_it_rolls()
        self.finger("touchCancel")
        self.assertLess(self.seconds_until_still(), SECOND)

    def test_keys_drive_but_not_while_somebody_writes(self) -> None:
        self.sit("On the floor")
        keyboard = self.page.keyboard
        keyboard.down("w")
        self.until_it_rolls()
        keyboard.press("Escape")
        self.assertLess(self.seconds_until_still(), SOON)
        keyboard.up("w")
        travelled = self.world.travelled
        self.page.get_by_label("Cozmo says").fill("")
        self.page.get_by_label("Cozmo says").press_sequentially("was wo wer", delay=60)
        time.sleep(0.4)
        self.assertEqual(self.world.travelled, travelled)

    def test_space_stops_even_when_a_button_was_clicked_last(self) -> None:
        self.sit("On the floor")
        self.page.locator("#language").click()
        self.page.keyboard.down("w")
        self.until_it_rolls()
        self.page.keyboard.press("Space")
        self.assertLess(self.seconds_until_still(), SOON)
        self.assertEqual(self.page.locator("html").get_attribute("lang"), "de")
        time.sleep(0.5)
        self.assertFalse(self.world.rolling)

    def test_a_quick_tap_on_a_step_is_a_whole_step(self) -> None:
        self.sit("On the floor")
        self.page.get_by_role("button", name="Turn left", exact=True).click()
        self.until_it_rolls()
        self.seconds_until_still()
        self.assertGreater(self.world.turned, 0.2)

    def test_the_place_stays_in_sight_and_can_be_corrected(self) -> None:
        self.sit("On the floor")
        self.page.keyboard.down("w")
        self.until_it_rolls()
        self.page.get_by_role("button", name="On the floor: change").click()
        self.assertLess(self.seconds_until_still(), SECOND)
        self.page.get_by_role("button", name="← On a table").click()
        self.wait_text("where", "On a table")
        self.assertEqual(self.service.seat.state(None)["place"], "table")
        self.until_it_rolls()

    def test_an_edge_without_a_way_back_says_what_to_do(self) -> None:
        self.put(885.0, 350.0, 0.0)
        self.sit("On a table")
        self.page.keyboard.down("s")
        self.wait_text("notice", "Lift it to the middle of the table")
        self.page.keyboard.up("s")
        self.page.get_by_role("button", name="Explore alone").click()
        self.wait_text("notice", "found no way on by itself")
        self.assertFalse(self.world.fell)

    def test_stop_stays_in_sight_wherever_the_page_is(self) -> None:
        self.page.set_viewport_size({"width": 667, "height": 375})
        self.page.evaluate("scrollTo(0, document.body.scrollHeight)")
        time.sleep(0.2)
        self.assertGreater(self.page.evaluate("scrollY"), 100)
        box = self.page.locator("#stop").bounding_box()
        self.assertGreaterEqual(box["y"], 0)
        self.assertLessEqual(box["y"] + box["height"], 375)

    def test_stop_stays_where_it_is_until_it_worked(self) -> None:
        stop = self.page.locator("#stop")
        for size in (PHONE, {"width": 390, "height": 844}, {"width": 320, "height": 640}):
            with self.subTest(size=size):
                self.page.set_viewport_size(size)
                before = stop.bounding_box()
                self.page.route("**/stop", lambda route: route.abort())
                stop.click()
                self.wait_text("status", "did not work")
                self.assertEqual(stop.bounding_box(), before)
                self.page.unroute_all(behavior="ignoreErrors")
                stop.click()
                self.page.locator("#status", has_text="did not work").wait_for(state="hidden", timeout=3000)

    def test_a_slow_network_is_named(self) -> None:
        self.sit("On the floor")
        self.page.route("**/wish", lambda route: (time.sleep(1.1), route.continue_()))
        self.page.keyboard.down("w")
        self.wait_text("notice", "too slow")
        self.assertFalse(self.world.rolling)
        self.page.unroute_all(behavior="ignoreErrors")

    def test_a_screen_reader_finds_small_steps(self) -> None:
        self.sit("On the floor")
        for name, moved in (
            ("Ahead", lambda: self.world.speed > 0),
            ("Turn left", lambda: self.world.spin > 0),
            ("Back", lambda: self.world.speed < 0),
        ):
            with self.subTest(name):
                self.page.get_by_role("button", name=name, exact=True).focus()
                self.page.keyboard.press("Enter")
                self.wait_within(SECOND, moved)
                self.assertLess(self.seconds_until_still(), 1.2)
                time.sleep(0.3)
        self.cozmo.lift()
        self.page.locator("[role=status]", has_text="Somebody holds Cozmo").wait_for()

    def test_everything_that_is_needed_to_drive_fits_on_a_phone(self) -> None:
        self.sit("On the floor")
        for name in ("stop", "seat", "pad-drive", "pad-head", "lift-up", "lift-down", "status"):
            with self.subTest(name):
                box = self.page.locator(f"#{name}").bounding_box()
                self.assertGreaterEqual(min(box["x"], box["y"]), 0)
                self.assertLessEqual(box["x"] + box["width"], PHONE["width"])
                self.assertLessEqual(box["y"] + box["height"], PHONE["height"])
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), PHONE["width"])


class TestPicture(PageHousehold):
    def test_it_shows_what_cozmo_sees_and_saves_a_photo_on_this_device_only(self) -> None:
        self.assertTrue(self.page.get_by_role("button", name="Save a photo").is_disabled())
        self.sit("On the floor")
        self.page.locator("#picture").wait_for(state="visible")
        before = len(self.asked)
        with self.page.expect_download() as download:
            self.page.get_by_role("button", name="Save a photo").click()
        photo = Image.open(download.value.path())
        self.assertEqual((photo.format, photo.size), ("JPEG", (320, 240)))
        self.assertGreater(max(photo.convert("L").getextrema()), 100)
        later = [url for url in self.asked[before:] if not url.endswith("/wish") and not url.startswith("blob:")]
        self.assertEqual(later, [])

    def pads(self, *names: str) -> list[dict[str, float]]:
        return [self.page.locator(f"#{name}").bounding_box() for name in names]

    def test_the_pads_stay_where_they_are_when_the_picture_comes_or_goes(self) -> None:
        for size in ({"width": 844, "height": 390}, {"width": 390, "height": 844}):
            with self.subTest(size=size):
                self.page.set_viewport_size(size)
                self.set_state("guest")
                self.sit("On the floor")
                self.page.locator("#dark", has_text="guests are here").wait_for()
                without = self.pads("pad-drive", "pad-head")
                self.set_state("idle")
                self.page.locator("#picture").wait_for(state="visible")
                self.assertEqual(self.pads("pad-drive", "pad-head"), without)
                self.page.get_by_role("button", name="Give the seat back").click()

    def test_guests_take_the_picture_away_and_the_page_says_why(self) -> None:
        self.sit("On the floor")
        self.page.locator("#picture").wait_for(state="visible")
        begin = time.monotonic()
        self.set_state("guest")
        self.page.locator("#picture").wait_for(state="hidden")
        self.assertLess(time.monotonic() - begin, SECOND)
        self.assertIn("guests are here", self.text("dark"))
        self.assertTrue(self.page.get_by_role("button", name="Save a photo").is_disabled())
        self.set_state("idle")
        self.page.locator("#picture").wait_for(state="visible")
        self.page.get_by_role("button", name="Camera").click()
        self.page.locator("#dark", has_text="switched the camera off").wait_for()

    def test_who_only_watches_sees_the_picture_and_can_stop(self) -> None:
        self.sit("On the floor")
        other = self.context.new_page()
        other.goto(f"http://{self.host}/")
        other.locator("#picture").wait_for(state="visible")
        self.assertTrue(other.locator("#seat").is_disabled())
        for stop in (other.get_by_role("button", name="Stop", exact=True).click, partial(other.keyboard.press, "Space")):
            self.page.keyboard.up("d")
            time.sleep(1.5)
            other.evaluate("document.activeElement.blur()")
            self.page.keyboard.down("d")
            self.until_it_rolls()
            stop()
            self.assertLess(self.seconds_until_still(), SOON)


class TestSaying(PageHousehold):
    language = "de-DE"

    def test_it_says_a_sentence_and_the_page_speaks_german(self) -> None:
        self.page.get_by_role("button", name="Cozmo fahren").click()
        self.wait_text("status", "Du fährst")
        field = self.page.get_by_label("Cozmo sagt")
        field.fill("Das Essen ist fertig")
        field.press("Enter")
        self.page.locator("#done", has_text="hat geklappt").wait_for()
        self.assertEqual(self.gateway.asked[0][1]["input"], "Das Essen ist fertig")
        self.assertNotIn("Essen", self.log.getvalue() + self.said() + "".join(self.asked))
        self.assertEqual(self.page.locator("html").get_attribute("lang"), "de")
        self.page.get_by_role("button", name="English").click()
        self.page.get_by_role("button", name="Give the seat back").wait_for()

    def test_what_cannot_be_spoken_stops_nothing(self) -> None:
        self.page.get_by_role("button", name="Cozmo fahren").click()
        self.wait_text("status", "Du fährst")
        field = self.page.get_by_label("Cozmo sagt")
        for number, (text, spoken) in enumerate(
            (("👨\u200d👩\u200d👧 da", "👨 👩 👧 da"), ("Hallo\u00a0du", "Hallo du")), 1
        ):
            field.fill(text)
            field.press("Enter")
            self.wait_for(partial(self.has_said, number))
            self.assertEqual(self.gateway.asked[-1][1]["input"], spoken)
            self.page.locator("#done", has_text="hat geklappt").wait_for()
        field.fill("\u200b ")
        field.press("Enter")
        time.sleep(0.5)
        self.assertEqual(len(self.gateway.asked), 2)
        self.assertEqual(self.complaints, [])

    def has_said(self, sentences: int) -> bool:
        return len(self.gateway.asked) == sentences

    def test_what_did_not_work_says_why(self) -> None:
        self.set_state("guest")
        self.page.get_by_role("button", name="Cozmo fahren").click()
        self.page.get_by_role("button", name="Nach Hause").click()
        self.page.locator("#done", has_text="hat nicht geklappt").wait_for()
        self.page.locator("#reason", has_text="guests are here").wait_for()

    def test_nothing_comes_from_elsewhere_and_nothing_complains(self) -> None:
        self.page.get_by_role("button", name="Cozmo fahren").click()
        self.page.get_by_role("button", name="Auf einem Tisch").click()
        self.page.locator("#picture").wait_for(state="visible")
        self.assertTrue(
            all(url.startswith(f"http://{self.host}/") for url in self.asked if not url.startswith("data:"))
        )
        self.assertEqual(self.complaints, [])


class TestHome(PageHousehold):
    def test_go_home_brings_it_back_to_its_charger(self) -> None:
        self.sit("On a table")
        self.page.get_by_role("button", name="Go home").click()
        self.page.locator("#notice", has_text="drives home").wait_for()
        self.wait_within(HOME_SECONDS, lambda: self.world.on_charger and not self.world.rolling)
        self.page.locator("#done", has_text="worked").wait_for()
