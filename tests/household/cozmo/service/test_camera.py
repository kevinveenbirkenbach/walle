import contextlib
import io
import os
import sys
import threading
from collections.abc import Iterator
from unittest import mock

from PIL import Image
from pycozmo import protocol_encoder as wire
from walle_cozmo import __main__ as command_line
from walle_cozmo import faces
from walle_cozmo.body import eye

from ._household import WAIT, Household

WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT


class Disk:
    def __init__(self) -> None:
        self.written: list[str] = []
        self.watching = False
        sys.addaudithook(self._see)

    def _see(self, event: str, details: tuple) -> None:
        if not self.watching or event != "open" or isinstance(details[0], int):
            return
        if isinstance(details[2], int) and details[2] & WRITING:
            self.written.append(str(details[0]))

    @contextlib.contextmanager
    def watched(self) -> Iterator[list[str]]:
        self.written.clear()
        self.watching = True
        try:
            with mock.patch.object(sys, "dont_write_bytecode", True):
                yield self.written
        finally:
            self.watching = False


DISK = Disk()


class TestLook(Household):
    def test_it_hands_over_one_picture_and_keeps_none(self) -> None:
        with DISK.watched() as written:
            code, _, data = self.order("look")
        self.assertEqual(code, 0)
        picture = Image.open(io.BytesIO(data))
        self.assertEqual((picture.format, picture.size), ("JPEG", (320, 240)))
        self.assertEqual(written, [])
        self.assertLess(len(self.log.getvalue()), 200)
        self.assertIsNone(self.robot._latest_image)
        self.wait_for(lambda: not self.cozmo.streaming)

    def test_the_disk_watch_sees_a_written_file(self) -> None:
        with DISK.watched() as written:
            self.set_state("idle")
        self.assertEqual(len(written), 1)

    def test_it_writes_no_picture_into_a_file_that_stays(self) -> None:
        path = self.folder / "picture.log"
        with path.open("w") as out, contextlib.redirect_stdout(out):
            self.assertEqual(command_line.main(["look"], str(self.path)), 1)
        self.assertEqual(path.read_bytes(), b"")
        self.assertEqual(self.cozmo.pictures, 0)

    def test_it_writes_no_picture_into_a_terminal_or_a_pipe(self) -> None:
        for way in (os.openpty, os.pipe):
            with self.subTest(way=way):
                reader, writer = way()
                self.addCleanup(os.close, reader)
                os.set_blocking(reader, False)
                with open(writer, "w") as out, contextlib.redirect_stdout(out):
                    self.assertEqual(command_line.main(["look"], str(self.path)), 1)
                    with self.assertRaises(BlockingIOError):
                        os.read(reader, 1)
        self.assertEqual(self.cozmo.pictures, 0)


class TestSign(Household):
    def test_a_light_and_a_sign_show_that_the_camera_is_on(self) -> None:
        self.change(eye, "SETTLE_PICTURES", 40)
        self.assertEqual(self.order("face", "happy")[0], 0)
        self.assertFalse(self.cozmo.light)
        order = self.order_in_background("look", "")
        self.wait_for(lambda: self.cozmo.streaming)
        self.assertTrue(self.cozmo.light)
        self.wait_for(lambda: self.shows(faces.CAMERA))
        self.assertTrue(order.result().ok)
        self.wait_for(lambda: not self.cozmo.streaming and not self.cozmo.light)
        self.wait_for(lambda: self.shows("happy"))
        self.assertEqual(self.order("face", faces.CAMERA)[0], 1)


class TestPrivacy(Household):
    def refuses(self) -> None:
        code, _, data = self.order("look")
        self.assertEqual((code, data), (1, b""))
        self.assertEqual(self.cozmo.pictures, 0)
        self.assertFalse(self.robot.guard.camera_on)

    def test_look_refuses_while_the_camera_has_to_stay_off(self) -> None:
        for state in ("guest", "muted", "unheard-of"):
            with self.subTest(state=state):
                self.set_state(state)
                self.refuses()
        self.set_state("idle")
        for prepare in (self.mute_file.touch, self.break_state, self.state_file.unlink):
            with self.subTest(prepare=prepare):
                self.set_state("idle")
                prepare()
                self.refuses()
                self.mute_file.unlink(missing_ok=True)

    def break_state(self) -> None:
        self.state_file.write_text("{", encoding="utf-8")

    def test_a_picture_in_a_strange_format_is_not_opened(self) -> None:
        self.cozmo.encoding = wire.ImageEncoding.JPEGColor
        self.change(eye, "SECONDS", 1.0)
        with mock.patch.object(Image, "open") as opened:
            self.assertEqual(self.order("look")[0], 1)
        opened.assert_not_called()
        self.assertGreater(self.cozmo.pictures, 3)

    def test_guests_close_the_camera_while_the_order_hangs(self) -> None:
        hanging = threading.Event()
        self.addCleanup(hanging.set)
        self.change(eye, "_settled", lambda *_: hanging.wait(WAIT))
        self.order_in_background("look", "")
        self.wait_for(lambda: self.cozmo.streaming)
        self.set_state("guest")
        self.assertLess(self.wait_for(lambda: not self.cozmo.streaming), 0.5)

    def test_a_running_stream_ends_when_guests_come(self) -> None:
        self.change(eye, "SETTLE_PICTURES", 10_000)
        for close in (lambda: self.set_state("guest"), self.mute_file.touch):
            with self.subTest(close=close):
                self.set_state("speaking")
                order = self.order_in_background("look", "")
                self.wait_for(lambda: self.cozmo.streaming)
                close()
                self.assertLess(self.wait_for(lambda: not self.cozmo.streaming), 0.5)
                answer = order.result()
                self.assertEqual((answer.ok, answer.picture), (False, b""))
