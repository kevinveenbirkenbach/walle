import os
import time
import unittest
from unittest import mock

from scripts.voice.panel import Unwatched
from tests.voice.room import Room

ON, OFF = "27=1", "27=0"


class LightTest(Room):
    def setUp(self):
        super().setUp()
        self.settings["panel"] = {"chip": "gpiochip0", "button": -1, "light": 27}

    def test_burns_while_the_device_is_open(self):
        self.start()
        self.until(lambda: self.lamp() == ON)
        (self.path / "run/mute").touch()
        self.until(lambda: self.device() == "closed")
        self.assertLess(self.until(lambda: self.lamp() == OFF), 0.5)

    def test_is_off_after_the_end(self):
        self.start()
        self.until(lambda: self.lamp() == ON)
        self.finish()
        self.assertEqual(self.lamp(), OFF)

    def test_burns_when_another_program_opens_the_microphone(self):
        (self.path / "run/mute").touch()
        self.start()
        time.sleep(0.2)
        self.assertNotEqual(self.lamp(), ON)
        (self.path / "asound/card2/pcm0c/sub0/status").write_text("state: RUNNING\n")
        self.until(lambda: self.lamp() == ON)

    @mock.patch("scripts.voice.listener.LIGHT_RETRY_SECONDS", 0.2)
    def test_no_working_light_means_the_microphone_never_opens(self):
        (self.path / "broken").touch()
        self.start()
        self.until(lambda: self.logs)
        time.sleep(1)
        self.assertFalse((self.path / "opened").exists())
        self.assertEqual((self.states, len(self.logs)), (["muted"], 1))
        (self.path / "broken").unlink()
        self.until(lambda: self.shown() == "idle" and self.lamp() == ON)

    def test_a_light_that_dies_closes_the_microphone(self):
        self.start()
        self.until(lambda: self.lamp() == ON and self.shown() == "idle")
        self.light.lamp.kill()
        self.until(lambda: self.device() == "closed" and self.shown() == "muted")

    def test_the_service_ends_when_nobody_switches_the_light(self):
        self.start()
        self.until(lambda: self.lamp() == ON)
        self.ended.set()
        self.thread.join(5)
        self.light.ended.set()
        self.light.join(5)
        with self.assertRaises(Unwatched):
            self.listener.step()


class ButtonTest(Room):
    def test_ends_with_the_service(self):
        self.settings["panel"] = {"chip": "gpiochip0", "button": 17, "light": -1}
        self.start()
        self.until(lambda: self.button.watcher)
        self.finish()
        with self.assertRaises(ProcessLookupError):
            os.kill(self.button.watcher.pid, 0)


if __name__ == "__main__":
    unittest.main()
