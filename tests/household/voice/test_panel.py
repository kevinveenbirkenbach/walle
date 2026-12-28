import os
import subprocess
import sys
import threading
import time
from dataclasses import replace
from unittest import main, mock

from scripts.household.voice.panel import Button, Display, Light, Unwatched
from tests.household.voice._room import CAMERA, PATIENCE, Room

ON, OFF = "27=1", "27=0"
BURN = """
import os, signal, sys
from pathlib import Path
from scripts.household.voice.config import Panel
from scripts.household.voice.panel import Light
room = Path(sys.argv[1])
light = Light(Panel(chip="gpiochip0", button=-1, light=27), "Coolpo Pana Audio", room / "asound")
light.step()
while not (room / "lamp").exists():
    pass
os.kill(os.getpid(), signal.SIGKILL)
"""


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

    def test_burns_while_nobody_knows_whether_the_microphone_is_open(self):
        for name in ("status", "cards"):
            with self.subTest(name):
                path = self.path / ("asound/card2/pcm0c/sub0/status" if name == "status" else "asound/cards")
                self.light = Light(self.config().panel, CAMERA, self.path / "asound")
                (self.path / "asound/card2/pcm0c/sub0/status").write_text("closed\n")
                self.light.step()
                self.assertNotEqual(self.lamp(), ON)
                path.unlink()
                path.mkdir()
                self.light.step()
                self.until(lambda: self.lamp() == ON)
                self.light.off()
                path.rmdir()
                self.unplug()
                self.plug(2)

    def test_a_strange_letter_in_the_list_of_cards_ends_nothing(self):
        with (self.path / "asound/cards").open("ab") as cards:
            cards.write(b" 6 [Odd            ]: USB-Audio - Geh\xc3\n")
        self.start()
        self.until(lambda: self.lamp() == ON and self.shown() == "idle")

    def test_sound_from_before_the_light_is_not_used(self):
        self.start()
        self.until(lambda: self.lamp() == ON and self.shown() == "idle")
        with mock.patch.object(self.light, "burning", return_value=0.1):
            self.say("wake*2 speech*8 silence*14")
            time.sleep(0.5)
        self.assertEqual(self.services.seen, [])
        self.until(lambda: self.light.burning() > self.senses.microphone.behind)
        self.say("wake*2 speech*8 silence*14")
        self.until(lambda: self.services.seen)

    @mock.patch("scripts.household.voice.listener.DARK_SECONDS", 0.2)
    def test_hears_nothing_while_the_light_is_dark(self):
        self.start()
        self.until(lambda: self.lamp() == ON and self.shown() == "idle")
        with mock.patch.object(self.light, "_open", return_value=False):
            self.until(lambda: self.lamp() == OFF)
            self.say("wake*2 speech*8 silence*14")
            self.until(lambda: self.device() == "closed" and self.shown() == "muted")
            time.sleep(0.3)
        self.assertEqual(self.services.seen, [])

    @mock.patch("scripts.household.voice.listener.LIGHT_RETRY_SECONDS", 0.2)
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

    def test_burns_when_a_second_card_has_the_same_name(self):
        self.start()
        self.until(lambda: self.lamp() == ON)
        with (self.path / "asound/cards").open("a") as cards:
            cards.write(" 5 [Audio_1        ]: USB-Audio - Coolpo Pana Audio\n")
        time.sleep(0.5)
        self.assertNotEqual(self.device(), "closed")
        self.assertEqual(self.lamp(), ON)

    def test_frees_the_pin_when_the_service_is_killed(self):
        (self.path / "asound/card2/pcm0c/sub0/status").write_text("state: RUNNING\n")
        ended = subprocess.run([sys.executable, "-c", BURN, str(self.path)], timeout=20, check=False)
        self.assertEqual((ended.returncode, self.lamp()), (-9, ON))
        dark = ["gpioset", "--chip", "gpiochip0", "-t", "0", OFF]
        self.until(lambda: subprocess.run(dark, capture_output=True, check=False).returncode == 0)

    def test_the_service_ends_when_nobody_switches_the_light(self):
        self.start()
        self.until(lambda: self.lamp() == ON)
        self.ended.set()
        self.thread.join(5)
        self.light.ended.set()
        self.light.join(5)
        with self.assertRaises(Unwatched):
            self.listener.step()


class DisplayTest(Room):
    @mock.patch("scripts.household.voice.listener.LIGHT_RETRY_SECONDS", 0.2)
    def test_without_a_light_he_hears_only_while_the_screen_shows_it(self):
        (self.path / "dark").touch()
        self.start()
        self.until(lambda: self.display.looked)
        time.sleep(0.5)
        self.assertFalse((self.path / "opened").exists())
        self.assertEqual((self.states, len(self.logs)), (["muted"], 1))
        (self.path / "dark").unlink()
        self.until(lambda: self.shown() == "idle" and self.device() != "closed")
        (self.path / "dark").touch()
        self.until(lambda: self.shown() == "muted" and self.device() == "closed")

    def test_a_screen_command_that_hangs_or_is_missing_shows_nothing(self):
        for command in (["sleep", "60"], ["no-such-command"]):
            with self.subTest(command[0]), mock.patch("scripts.household.voice.panel.LINE_SECONDS", 0.1):
                self.settings["screen"]["seen"] = command
                display = Display(self.config().panel, self.config().screen)
                display.step()
                self.assertFalse(display.sees())

    def test_an_old_look_at_the_screen_does_not_count(self):
        display = Display(self.config().panel, self.config().screen)
        display.step()
        self.assertTrue(display.sees())
        with mock.patch("scripts.household.voice.panel.LONGEST_SECONDS", 0.05):
            time.sleep(0.1)
            self.assertFalse(display.sees())

    def test_the_sign_is_renewed_before_the_screen_goes_dark(self):
        self.start()
        self.listener.tools = self.tools = replace(self.tools, config=self.darker(1.0))
        self.until(lambda: self.shown() == "idle")
        first = (self.path / "run/state.json").stat().st_ino
        self.until(lambda: (self.path / "run/state.json").stat().st_ino != first)
        time.sleep(1.5)
        self.assertEqual((self.shown(), self.logs), ("idle", []))
        self.sign("hot")
        self.until(lambda: self.logs)

    def darker(self, seconds):
        config = self.config()
        return replace(config, screen=replace(config.screen, dark_seconds=seconds))

    def test_a_light_makes_the_screen_unneeded(self):
        self.settings["panel"] = {"chip": "gpiochip0", "button": -1, "light": 27}
        (self.path / "dark").touch()
        self.start()
        self.until(lambda: self.shown() == "idle" and self.lamp() == ON)


class ButtonTest(Room):
    def test_ends_with_the_service(self):
        self.settings["panel"] = {"chip": "gpiochip0", "button": 17, "light": -1}
        self.start()
        self.until(lambda: self.button.watcher)
        self.finish()
        with self.assertRaises(ProcessLookupError):
            os.kill(self.button.watcher.pid, 0)

    def test_an_end_while_the_program_still_starts_ends_it_too(self):
        begun, start = threading.Event(), subprocess.Popen

        def slow_start(*words, **more):
            begun.set()
            time.sleep(0.3)
            return start(*words, **more)

        button = Button(replace(self.config().panel, chip="gpiochip0", button=17), lambda: None, self.logs.append)
        with mock.patch("scripts.household.voice.panel.subprocess.Popen", slow_start):
            button.start()
            self.assertTrue(begun.wait(PATIENCE))
            button.end()
            button.join(PATIENCE)
        self.addCleanup(lambda: button.watcher.poll() is None and button.watcher.kill())
        self.assertFalse(button.is_alive())
        self.assertEqual(self.logs, [])


if __name__ == "__main__":
    main()
