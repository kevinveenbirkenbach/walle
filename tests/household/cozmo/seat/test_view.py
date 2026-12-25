import io
import time
from functools import partial

from PIL import Image
from pycozmo import protocol_encoder as wire
from walle_cozmo import faces
from walle_cozmo.seat import seat

from ..service.test_camera import DISK
from ._driver import DrivenHousehold

SECOND = 1.0


class TestPicture(DrivenHousehold):
    def test_everybody_who_watches_sees_what_the_robot_sees(self) -> None:
        self.ready(450.0, 350.0, 0.0)
        first, second = self.watch(), self.watch()
        self.wait_for(lambda: min(first.pictures, second.pictures) > 5)
        picture = Image.open(io.BytesIO(first.picture))
        self.assertEqual((picture.format, picture.size), ("JPEG", (320, 240)))
        self.assertTrue(self.cozmo.light)

    def test_the_camera_is_off_while_nobody_drives_or_nobody_watches(self) -> None:
        watcher = self.watch()
        self.wait_for(lambda: watcher.dark == "free")
        driver = self.ready(450.0, 350.0, 0.0)
        self.wait_for(lambda: watcher.pictures)
        watcher.close()
        self.wait_for(lambda: not self.cozmo.streaming and not self.cozmo.light)
        self.assertEqual(
            driver.say("wish", {"ahead": 0, "turn": 0, "head": 0, "lift": 0, "fast": False})["camera"], "nobody"
        )
        again = self.watch()
        self.wait_for(lambda: again.pictures)
        driver.say("leave", True)
        self.wait_for(lambda: again.dark == "free" and not self.cozmo.streaming)

    def test_one_picture_for_somebody_else_is_named_and_shown_to_nobody(self) -> None:
        self.put(450.0, 350.0, 0.0)
        watcher = self.watch()
        look = self.order_in_background("look", "")
        self.wait_for(lambda: self.cozmo.light and self.service.seat.state(None)["camera"] == "look")
        self.assertTrue(look.result().ok)
        self.wait_for(lambda: self.service.seat.state(None)["camera"] == "free")
        self.assertEqual(watcher.pictures, 0)

    def test_the_driver_can_drive_without_a_picture(self) -> None:
        driver, watcher = self.ready(450.0, 350.0, 0.0), self.watch()
        self.wait_for(lambda: watcher.pictures)
        driver.say("camera", False)
        self.wait_for(lambda: watcher.dark == "off" and not self.cozmo.streaming)
        driver.hold(ahead=1.0)
        self.until_it_rolls()
        driver.say("camera", True)
        seen = watcher.pictures
        self.wait_for(lambda: watcher.pictures > seen)

    def test_a_face_still_shows_that_the_camera_is_on(self) -> None:
        driver, _ = self.ready(450.0, 350.0, 0.0), self.watch()
        self.wait_for(lambda: self.cozmo.streaming)
        driver.say("do", "happy")
        self.wait_for(lambda: self.cozmo.screen == wire_image(faces.draw_watched("happy")))
        driver.say("camera", False)
        self.wait_for(lambda: self.shows("happy"))

    def test_there_is_no_more_than_a_handful_of_viewers(self) -> None:
        self.change(seat, "MAX_VIEWERS", 2)
        self.ready(450.0, 350.0, 0.0)
        kept = self.watch(), self.watch()
        self.wait_for(lambda: all(watcher.pictures for watcher in kept))
        third = self.watch()
        time.sleep(0.5)
        self.assertEqual(third.pictures, 0)


class TestGuests(DrivenHousehold):
    def test_the_picture_ends_when_the_house_does_not_allow_it_any_more(self) -> None:
        driver = self.ready(450.0, 350.0, 0.0)
        watcher = self.watch()
        for name, close, word in (
            ("guests", lambda: self.set_state("guest"), "guest"),
            ("muted", lambda: self.set_state("muted"), "muted"),
            ("the switch", self.mute_file.touch, "muted"),
            ("a state nobody knows", lambda: self.set_state("unheard-of"), "unknown"),
            ("a state that is no text", lambda: self.set_state(["idle"]), "unknown"),
            ("a broken file", lambda: self.state_file.write_text("{", encoding="utf-8"), "unknown"),
            ("no file", self.state_file.unlink, "unknown"),
        ):
            with self.subTest(name):
                self.mute_file.unlink(missing_ok=True)
                self.set_state("idle")
                seen = watcher.pictures
                self.wait_for(partial(watcher.has_more_than, seen + 2))
                driver.hold(turn=0.5)
                self.until_it_rolls()
                closed = time.monotonic()
                close()
                self.wait_within(SECOND, lambda: not self.cozmo.streaming and not self.cozmo.light)
                self.wait_within(SECOND, partial(watcher.says_dark, word))
                time.sleep(0.5)
                self.assertLess(watcher.last - closed, SECOND)
                self.assertTrue(self.world.rolling)
                self.assertEqual(driver.state["camera"], word)

    def test_no_picture_is_on_a_disk_or_in_a_log(self) -> None:
        with DISK.watched() as written:
            driver, watcher = self.ready(450.0, 350.0, 0.0), self.watch()
            driver.hold(ahead=0.5, turn=0.5)
            self.wait_for(lambda: watcher.pictures > 20)
        self.assertEqual(written, [])
        self.assertLess(len(self.log.getvalue()), 200)
        driver.close()
        self.wait_for(lambda: self.service.seat.frames.next(-1, 0.0)[1] is None)
        self.assertIsNone(self.robot._latest_image)


def wire_image(picture: Image.Image) -> bytes:
    from pycozmo.image_encoder import ImageEncoder

    return bytes(wire.DisplayImage(image=ImageEncoder(picture).encode()).image)
