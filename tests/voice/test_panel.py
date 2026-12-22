import time
import unittest

from tests.voice.room import Room


class LightTest(Room):
    def setUp(self):
        super().setUp()
        self.settings["panel"] = {"chip": "gpiochip0", "button": -1, "light": 27}
        self.lamp = self.path / "lamp"

    def test_burns_while_the_device_is_open(self):
        self.start()
        self.until(self.lamp.exists)
        self.assertEqual(self.lamp.read_text(), "27=1")
        (self.path / "run/mute").touch()
        self.until(lambda: self.device() == "closed")
        self.assertLess(self.until(lambda: not self.lamp.exists()), 0.5)

    def test_burns_when_another_program_opens_the_microphone(self):
        (self.path / "run/mute").touch()
        self.start()
        time.sleep(0.2)
        self.assertFalse(self.lamp.exists())
        (self.path / "asound/card2/pcm0c/sub0/status").write_text("state: RUNNING\n")
        self.until(self.lamp.exists)

    def test_no_working_light_means_no_open_microphone(self):
        (self.path / "broken").touch()
        self.start()
        self.until(lambda: self.logs)
        self.until(lambda: self.device() == "closed" and self.shown() == "muted")
        opened = (self.path / "opened").stat().st_size
        time.sleep(3)
        self.assertEqual((self.path / "opened").stat().st_size, opened)
        self.assertEqual(len(self.logs), 1)


if __name__ == "__main__":
    unittest.main()
