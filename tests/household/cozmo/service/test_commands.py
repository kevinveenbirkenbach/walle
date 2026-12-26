import io
import time
import unittest
import unittest.mock
import wave
from functools import partial
from itertools import combinations

import numpy as np
from PIL import Image, ImageChops
from pycozmo import protocol_encoder as wire
from walle_cozmo import faces, service, voice
from walle_cozmo.answers import Refused
from walle_cozmo.body import guard, stick

from . import _sheet as sheet
from ._household import KEY, Household, tone


class TestSleeping(Household):
    awake = False

    def test_it_waits_and_finds_cozmo_when_it_wakes(self) -> None:
        for order in (("status",), ("look",), ("say", "hello"), ("face", "happy"), ("drive", "100"), ("go-home",)):
            with self.subTest(order=order):
                code, sentence, picture = self.order(*order)
                self.assertEqual((code, picture), (1, b""))
                self.assertEqual(len(sentence.splitlines()), 1)
        self.assertEqual(self.order("stop")[0], 0)
        self.wait_for(lambda: self.cozmo.cable.knocks >= 3)
        self.assertLessEqual(len(self.log.getvalue().splitlines()), 8)
        self.cozmo.wake()
        self.wait_for(lambda: self.robot is not None)
        self.assertEqual(self.order("status")[0], 0)

    def test_it_says_why_there_is_no_connection(self) -> None:
        said = {self.order("status")[1]}
        for word in ("absent", "listening", "deaf", "refused", "joined"):
            stick.STATE.write_text(f"{word}\n", encoding="utf-8")
            said.add(self.order("status")[1])
        self.assertEqual(len(said), 6)
        self.assertEqual(len([sentence for sentence in said if sentence.startswith("Cozmo sleeps. ")]), 1)
        stick.STATE.unlink()
        self.assertIn("walle-cozmo-wifi", self.order("drive", "100")[1])


class TestOrders(Household):
    def test_every_order_ends_with_a_code_and_one_sentence(self) -> None:
        orders = {
            ("status",): 0,
            ("face", "happy"): 0,
            ("face", "nobody"): 1,
            ("face",): 1,
            ("say", "Dinner is ready"): 0,
            ("say",): 1,
            ("say", "a" * 301): 1,
            ("turn", "90"): 1,
            ("drive", "200"): 0,
            ("turn", "-45"): 0,
            ("turn", "0"): 1,
            ("turn",): 1,
            ("drive", "far"): 1,
            ("drive", "50.5"): 1,
            ("look",): 0,
            ("look", "there"): 1,
            ("dance",): 1,
            ("stop",): 0,
        }
        for order, expected in orders.items():
            with self.subTest(order=order):
                code, sentence, _ = self.order(*order)
                self.assertEqual(code, expected, sentence)
                self.assertEqual(len(sentence.splitlines()), 1)
        self.assertEqual(self.order()[0], 1)
        self.assertEqual(self.order("drive", "1", "2")[0], 1)

    def test_it_says_the_text_with_his_voice(self) -> None:
        self.gateway.sound = tone(24000, 0.5, 2)
        self.assertEqual(self.order("say", "Dinner is ready")[0], 0)
        [(key, body)] = self.gateway.asked
        self.assertEqual(key, f"Bearer {KEY}")
        self.assertEqual((body["input"], body["model"], body["response_format"]), ("Dinner is ready", "tts-1", "wav"))
        self.assertAlmostEqual(len(self.cozmo.sound) / voice.RATE, 0.5, delta=0.05)
        self.assertNotIn(KEY, self.log.getvalue())
        self.assertNotIn("Dinner", self.log.getvalue())

    def test_a_gateway_that_fails_ends_the_order(self) -> None:
        self.gateway.status = 401
        self.assertEqual(self.order("say", "hello")[0], 1)
        self.gateway.status, self.gateway.sound = 200, b"no sound at all"
        self.assertEqual(self.order("say", "hello")[0], 1)
        self.assertEqual(bytes(self.cozmo.sound), b"")

    def test_stop_ends_the_sound(self) -> None:
        self.gateway.sound = tone(22050, 8.0, 1)
        order = self.order_in_background("say", "a long story")
        self.wait_for(lambda: len(self.cozmo.sound) > 0)
        self.assertEqual(self.order("stop")[0], 0)
        self.assertFalse(order.result().ok)
        self.assertLess(len(self.cozmo.sound) / voice.RATE, 2.0)

    def test_the_second_order_gets_a_clear_answer(self) -> None:
        first = self.roll("drive", "300")
        code, sentence, _ = self.order("turn", "90")
        self.assertEqual(code, 1)
        self.assertIn("drive", sentence)
        self.assertEqual(self.order("status")[0], 0)
        self.assertTrue(first.result().ok)
        self.assertEqual(self.world.turned < 0.1, True)
        self.assertEqual(self.order("turn", "90")[0], 0)

    def test_a_silent_cozmo_did_nothing(self) -> None:
        self.gateway.sound = tone(22050, 4.0, 1)
        order = self.order_in_background("say", "a story")
        self.wait_for(lambda: len(self.cozmo.sound) > 0)
        self.cozmo.cut()
        self.assertFalse(order.result().ok)
        for order in (("face", "happy"), ("say", "hello"), ("status",)):
            with self.subTest(order=order):
                self.assertEqual(self.order(*order)[0], 1)

    def test_a_face_that_does_not_arrive_is_no_success(self) -> None:
        self.cozmo.cut()
        self.assertEqual(self.order("face", "happy")[0], 1)
        self.assertTrue(self.robot.silent)
        asked = time.monotonic()
        self.assertEqual(self.order("face", "happy")[0], 1)
        self.assertLess(time.monotonic() - asked, 1.0)

    def test_a_caller_who_fails_to_come_in_shuts_nobody_out(self) -> None:
        with unittest.mock.patch.object(service, "DOOR_SECONDS", 0.05):
            door = self.service._listener
            broken = unittest.mock.Mock(wraps=door, accept=unittest.mock.Mock(side_effect=OSError(24, "Too many open files")))
            self.service._listener = broken
            self.order("status")
            self.wait_for(lambda: broken.accept.call_count >= 2)
            self.service._listener = door
        self.assertEqual(self.order("status")[0], 0)

    def test_every_face_reaches_the_screen(self) -> None:
        for name in faces.FACES:
            with self.subTest(face=name):
                self.assertEqual(self.order("face", name)[0], 0)
                self.wait_for(partial(self.shows, name))


class TestStrangers(Household):
    def test_a_user_who_is_no_caller_gets_nothing(self) -> None:
        self.service._callers = set()
        code, _, _ = self.order("drive", "200")
        self.assertEqual(code, 1)
        self.assertEqual(self.world.travelled, 0.0)


class TestFaces(unittest.TestCase):
    def test_every_screen_differs_from_every_other(self) -> None:
        for one, other in combinations(faces.SCREENS, 2):
            with self.subTest(one=one, other=other):
                difference = ImageChops.logical_xor(faces.draw(one), faces.draw(other))
                self.assertGreater(sum(pixel > 0 for pixel in difference.get_flattened_data()), 150)

    def test_the_contact_sheet_shows_every_screen_as_it_is(self) -> None:
        with Image.open(sheet.SHEET) as drawn:
            for name, place in sheet.tiles():
                with self.subTest(screen=name):
                    self.assertEqual(drawn.convert("L").crop(place).tobytes(), sheet.screen(name).tobytes())


class TestVoice(unittest.TestCase):
    def test_every_rate_becomes_22_khz_mono_and_keeps_its_pitch(self) -> None:
        for rate in (16000, 22050, 24000, 44100, 48000):
            for channels in (1, 2):
                with self.subTest(rate=rate, channels=channels):
                    with wave.open(io.BytesIO(voice.to_robot(tone(rate, 0.5, channels)))) as sound:
                        self.assertEqual((sound.getframerate(), sound.getnchannels()), (22050, 1))
                        samples = np.frombuffer(sound.readframes(sound.getnframes()), dtype="<i2")
                    self.assertAlmostEqual(samples.size / 22050, 0.5, delta=0.01)
                    loudest = np.argmax(np.abs(np.fft.rfft(samples))) * 22050 / samples.size
                    self.assertAlmostEqual(loudest, 440.0, delta=5.0)

    def test_sound_it_cannot_play_is_refused(self) -> None:
        for sound in (b"", b"RIFF", tone(22050, 0.0, 1)):
            with self.subTest(sound=sound), self.assertRaises(Refused):
                voice.to_robot(sound)


class TestGuard(Household):
    def test_only_known_packets_reach_the_robot(self) -> None:
        dangerous = [
            wire.DriveWheels(lwheel_speed_mmps=100.0, rwheel_speed_mmps=100.0),
            wire.TurnInPlaceAtSpeed(),
            wire.FirmwareUpdate(data=(0,) * 1024),
            wire.ShutdownRobot(),
            wire.WifiOff(),
            wire.MoveLift(),
            wire.SetLiftHeight(height_mm=80.0),
            wire.EnableStopOnCliff(enable=False),
            wire.EnableCamera(),
            wire.AppendPathSegLine(to_x=300.0, speed_mmps=200.0),
            wire.ExecutePath(event_id=1),
            wire.NvStorageOp(tag=wire.NvEntryTag.NVEntry_CameraCalib, op=wire.NvOperation.NVOP_WRITE),
        ]
        with self.assertLogs(guard.LOG, "WARNING") as log:
            for packet in dangerous:
                self.robot.conn.send(packet)
        self.assertEqual(len(log.records), len(dangerous))
        self.assertEqual(self.order("face", "happy")[0], 0)
        self.assertFalse(self.cozmo.received.keys() & {type(packet).__name__ for packet in dangerous[:7]})
        self.assertFalse(self.cozmo.received.keys() & {"ExecutePath", "AppendPathSegLine", "NvStorageOp"})
        self.wait_for(lambda: self.world.stop_on_edge)
        self.assertFalse(self.cozmo.streaming)
        self.assertEqual(self.world.travelled, 0.0)
