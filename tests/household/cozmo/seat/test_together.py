import json
import threading
import time
from functools import partial

from pycozmo import charger_handling as dock
from walle_cozmo import faces, voice
from walle_cozmo.body.home import Home
from walle_cozmo.seat import seat

from ._driver import STILL, DrivenHousehold, Driver
from .test_view import wire_image

HOME_SECONDS = 100.0


class TestTogether(DrivenHousehold):
    place = "table"

    def off_the_charger(self) -> Driver:
        driver = self.sit_down()
        self.wait_for(lambda: "place" in driver.say("wish", STILL))
        driver.say("place", self.place)
        driver.hold(ahead=1.0)
        self.wait_for(lambda: self.world.x > 330.0)
        driver.let_go()
        self.seconds_until_still()
        return driver

    def wait_until_home(self, driver: Driver) -> None:
        self.wait_within(HOME_SECONDS, lambda: driver.state["done"]["name"] == "home")

    def test_the_way_home_has_the_camera_for_itself_while_somebody_watches(self) -> None:
        tries = []
        real = Home._attempt

        def attempt(home: Home) -> bool:
            tries.append(home)
            return real(home)

        self.change(Home, "_attempt", attempt)
        driver = self.off_the_charger()
        watcher = self.watch()
        self.wait_for(lambda: watcher.pictures > 3)
        driver.say("do", "home")
        self.wait_until_home(driver)
        self.assertTrue(driver.state["done"]["ok"], driver.state["done"])
        self.assertEqual(len(tries), 1)
        self.assertNotIn("dropped a EnableCamera", self.log.getvalue())

    def test_walle_gets_a_picture_right_after_a_watched_drive(self) -> None:
        for _ in range(3):
            driver = self.ready(450.0, 350.0, 0.0)
            watcher = self.watch()
            self.wait_for(partial(watcher.has_more_than, 3))
            driver.say("leave", True)
            code, sentence, _ = self.order("look")
            self.assertEqual(code, 0, sentence)
            watcher.close()
            driver.close()

    def test_a_face_on_the_way_home_waits_until_the_camera_sign_is_gone(self) -> None:
        driver = self.off_the_charger()
        driver.say("do", "home")
        sign = wire_image(faces.draw(faces.CAMERA))
        self.wait_for(lambda: self.cozmo.streaming and self.cozmo.screen == sign)
        driver.say("do", "happy")
        self.assertEqual(set(self.during(0.5, lambda: self.cozmo.screen == sign or not self.cozmo.streaming)), {True})
        self.order("stop")
        self.wait_for(lambda: self.shows("happy"))

    def test_explore_does_not_disturb_the_way_home(self) -> None:
        driver = self.off_the_charger()
        driver.say("do", "home")
        self.until_it_rolls()
        driver.say("explore", True)
        self.wait_until_home(driver)
        self.assertTrue(driver.state["done"]["ok"], driver.state["done"])
        self.assertEqual(set(self.during(1.0, lambda: self.world.on_charger)), {True})

    def test_a_way_home_that_breaks_frees_the_seat_and_the_robot(self) -> None:
        def broken(*_: object, **__: object) -> None:
            raise ValueError("odd picture")

        self.change(dock, "observe", broken)
        driver = self.off_the_charger()
        driver.say("do", "home")
        driver.close()
        self.wait_for(lambda: self.service.seat.state(None)["seat"] == "free")
        self.wait_for(lambda: self.order("face", "happy")[0] == 0)

    def test_home_goes_while_a_stopped_sentence_still_waits_for_its_voice(self) -> None:
        driver = self.ready(450.0, 350.0, 180.0)
        real = voice.fetch
        self.change(voice, "fetch", lambda *call: (time.sleep(2.0), real(*call))[1])
        driver.say("say", "hello")
        time.sleep(0.2)
        driver.say("stop", True)
        driver.say("do", "home")
        self.wait_for(lambda: driver.say("wish", STILL)["home"])
        driver.say("stop", True)

    def test_what_was_asked_before_a_stop_does_nothing_after_it(self) -> None:
        self.change(seat, "LATE_MS", 60_000)
        driver = self.ready(450.0, 350.0, 180.0)
        old = driver.state["tick"]
        time.sleep(0.05)
        self.assertEqual(self.order("stop")[0], 0)
        before = self.world.travelled + self.world.turned
        for asked in ({"do": "home"}, {"do": "sound"}, {"say": "hello"}, {"explore": True}):
            with self.subTest(asked=asked):
                self.assertTrue(driver.raw(json.dumps({"seen": old, **asked}).encode())["late"])
        time.sleep(1.5)
        self.assertEqual(driver.say("wish", STILL)["done"]["number"], 0)
        self.assertEqual(self.world.travelled + self.world.turned, before)
        self.assertEqual(self.gateway.asked, [])
        self.assertFalse(any(self.cozmo.sound))
        driver.say("do", "home")
        self.until_it_rolls()

    def test_the_camera_that_looks_for_the_way_is_named_and_shown_to_nobody(self) -> None:
        driver = self.off_the_charger()
        driver.say("camera", False)
        watcher = self.watch()
        driver.say("do", "home")
        self.wait_for(lambda: self.cozmo.streaming and watcher.says_dark("searching"))
        driver.close()
        self.wait_for(lambda: self.service.seat.state(None)["seat"] == "free")
        self.wait_for(lambda: self.cozmo.streaming and self.service.seat.state(None)["camera"] == "searching")
        self.order("stop")
        self.wait_for(lambda: not self.cozmo.streaming and watcher.says_dark("free"))
        self.assertEqual(watcher.pictures, 0)

    def test_a_sentence_that_hangs_ends_with_its_driver(self) -> None:
        hangs, real = threading.Event(), voice.fetch
        self.addCleanup(hangs.set)
        self.change(voice, "fetch", lambda *call: (hangs.wait(20.0), real(*call))[1])
        first = self.ready(450.0, 350.0, 0.0)
        self.assertTrue(first.say("say", "hello")["busy"])
        first.say("leave", True)
        second = self.ready(450.0, 350.0, 0.0)
        self.assertFalse(second.state["busy"])
        second.say("do", "sound")
        self.wait_until_done(second, 1)
        self.assertTrue(second.state["done"]["ok"], second.state["done"])
        hangs.set()
        self.wait_for(lambda: self.gateway.asked)
        time.sleep(0.5)
        self.assertEqual(second.say("wish", STILL)["done"]["number"], 1)

    def test_a_robot_that_falls_asleep_under_its_driver_asks_again_when_it_wakes(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        driver.hold(ahead=1.0)
        self.until_it_rolls()
        self.cozmo.cut()
        self.wait_for(lambda: driver.state["robot"] == "asleep")
        self.assertEqual((driver.state["seat"], driver.state["camera"]), ("yours", "asleep"))
        self.assertFalse(self.world.rolling)
        self.cozmo.wake()
        self.wait_for(lambda: driver.state.get("why") == "place")
        time.sleep(0.3)
        self.assertFalse(self.world.rolling)
        driver.say("place", self.place)
        driver.let_go()
        self.wait_for(lambda: self.robot.guard.reason is None)
        driver.hold(ahead=1.0)
        self.until_it_rolls()

    def test_walle_backs_only_over_ground_the_driver_left_straight_behind(self) -> None:
        self.put(300.0, 350.0, 0.0)
        self.assertEqual(self.order("drive", "100")[0], 0)
        driver = self.sit_down()
        self.wait_for(lambda: driver.say("wish", STILL).get("place") == "")
        driver.say("place", "table")
        driver.hold(turn=1.0)
        self.wait_for(lambda: self.world.heading > 0.9)
        driver.hold(turn=-1.0)
        self.wait_for(lambda: self.world.heading < 0.3)
        driver.let_go()
        self.seconds_until_still()
        self.assertLess(self.robot.motion.known_behind, 30.0)
        self.put(450.0, 350.0, 0.0)
        self.wait_for(lambda: driver.say("wish", STILL).get("place") == "")
        driver.say("place", "table")
        driver.hold(ahead=1.0)
        self.wait_for(lambda: self.world.x > 510.0)
        driver.let_go()
        self.seconds_until_still()
        driver.say("leave", True)
        self.assertGreater(self.robot.motion.known_behind, 40.0)
        self.wait_for(lambda: self.order("drive", "-30")[0] == 0)

    def test_home_from_an_edge_first_goes_back_the_way_it_came(self) -> None:
        driver = self.ready(710.0, 350.0, 0.0)
        driver.hold(ahead=1.0, turn=0.1)
        self.wait_for(lambda: driver.state["stopped"] == "edge")
        driver.let_go()
        self.wait_for(lambda: driver.say("wish", STILL)["stopped"] == "edge")
        begin = self.world.travelled
        driver.say("do", "home")
        self.wait_for(lambda: self.world.travelled > begin + 40.0)
        self.wait_for(lambda: not self.robot.edge)
        self.assertFalse(self.world.fell)
        driver.say("stop", True)
        self.wait_until_home(driver)
        self.assertIn("told to stop", driver.state["done"]["sentence"])

    def test_a_driver_who_never_says_anything_frees_the_seat_soon(self) -> None:
        self.change(seat, "FIRST_SECONDS", 0.5)
        self.sit_down()
        self.wait_within(1.5, lambda: self.service.seat.state(None)["seat"] == "free")

    def test_a_place_said_before_a_lift_does_not_count_after_it(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        old = driver.state["tick"]
        self.cozmo.lift()
        self.wait_for(lambda: driver.say("wish", STILL)["lifted"])
        self.cozmo.put_down(450.0, 350.0, 0.0)
        self.wait_for(lambda: not driver.say("wish", STILL)["lifted"])
        self.assertEqual(driver.raw(b'{"seen": %d, "place": "floor"}' % old)["place"], "")
        self.assertEqual(driver.say("place", "floor")["place"], "floor")
