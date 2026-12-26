from __future__ import annotations

import contextlib
import http.server
import io
import json
import logging
import math
import struct
import tempfile
import threading
import time
import unittest
import unittest.mock
import wave
from collections.abc import Callable
from pathlib import Path

from pycozmo import charger_handling
from pycozmo.image_encoder import ImageDecoder
from walle_cozmo import __main__ as command_line
from walle_cozmo import faces, house, service, settings
from walle_cozmo.answers import Answer
from walle_cozmo.body import stick
from walle_cozmo.body.robot import Robot

from .robot._cozmo import SimulatedCozmo
from .robot._world import Charger, World

KEY = "key-of-the-test-gateway"
TABLE = (900.0, 700.0)
CHARGER = Charger(100.0, 350.0, 0.0)
WAIT = 15.0


def quiet_now() -> tuple[str, str]:
    now = time.gmtime()
    return f"{(now.tm_hour - 1) % 24:02}:00", f"{(now.tm_hour + 2) % 24:02}:00"


def loud_now() -> tuple[str, str]:
    now = time.gmtime()
    return f"{(now.tm_hour + 10) % 24:02}:00", f"{(now.tm_hour + 12) % 24:02}:00"


def tone(rate: int, seconds: float, channels: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        for index in range(int(rate * seconds)):
            value = int(12000 * math.sin(2 * math.pi * 440 * index / rate))
            writer.writeframes(struct.pack("<h", value) * channels)
    return out.getvalue()


class Gateway(http.server.ThreadingHTTPServer):
    def __init__(self, sound: bytes) -> None:
        super().__init__(("127.0.0.1", 0), _Voice)
        self.sound = sound
        self.status = 200
        self.asked: list[tuple[str, dict]] = []
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/v1/audio/speech"


class _Voice(http.server.BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.asked.append((self.headers["Authorization"], body))
        self.send_response(self.server.status)
        self.send_header("Content-Length", str(len(self.server.sound)))
        self.end_headers()
        self.wfile.write(self.server.sound)

    def log_message(self, *_: object) -> None:
        return None


class Household(unittest.TestCase):
    awake = True
    quiet = False
    charger = CHARGER

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.state_file = self.folder / "state.json"
        self.mute_file = self.folder / "mute"
        self.set_state("idle")
        self.change(house, "clock_is_set", lambda: True)
        self.change(stick, "STATE", self.folder / "stick")
        stick.STATE.write_text("asleep\n", encoding="utf-8")
        self.gateway = Gateway(tone(24000, 0.6, 1))
        self.addCleanup(self.gateway.server_close)
        self.addCleanup(self.gateway.shutdown)
        self.world = World(TABLE, self.charger)
        self.world.sit_on_charger()
        self.cozmo = SimulatedCozmo(self.world)
        self.addCleanup(self.cozmo.close)
        self.stdout = self.enterContext(tempfile.TemporaryFile("w+", dir=command_line.MEMORY, encoding="utf-8"))
        self.log = io.StringIO()
        handler = logging.StreamHandler(self.log)
        for name in ("walle_cozmo", "pycozmo"):
            logger = logging.getLogger(name)
            logger.setLevel(logging.INFO)
            logger.propagate = False
            logger.addHandler(handler)
            self.addCleanup(logger.removeHandler, handler)
        self.change(service, "WAKE_SECONDS", 2.0)
        self.change(service, "SLEEP_SECONDS", 0)
        self.change(charger_handling, "SETTLE_TIME", 0.15)
        self.path = self.folder / "orders.sock"
        self.start_service(quiet_now() if self.quiet else loud_now())

    def change(self, module: object, name: str, value: object) -> None:
        patch = unittest.mock.patch.object(module, name, value)
        patch.start()
        self.addCleanup(patch.stop)

    def set_state(self, state: object) -> None:
        text = json.dumps({"state": state, "since": "2026-12-22T12:00:00Z", "by": "test"})
        part = self.state_file.with_suffix(".part")
        part.write_text(text, encoding="utf-8")
        part.replace(self.state_file)

    def configuration(self, quiet: tuple[str, str]) -> dict[str, object]:
        host, port = self.cozmo.cable.address
        return {
            "robot_host": host,
            "robot_port": port,
            "state_file": str(self.state_file),
            "mute_file": str(self.mute_file),
            "quiet_from": quiet[0],
            "quiet_to": quiet[1],
            "timezone": "UTC",
            "speech_url": self.gateway.url,
            "speech_model": "tts-1",
            "speech_voice": "alloy",
            "callers": ["root"],
        }

    def start_service(self, quiet: tuple[str, str]) -> None:
        checked = settings.parse(self.configuration(quiet), "test")
        listener = service.open_socket(self.path)
        self.service = service.Service(checked, KEY, listener)
        runner = threading.Thread(target=self.service.run, daemon=True)
        runner.start()
        self.addCleanup(runner.join)
        self.addCleanup(self.service.quit)
        if self.awake:
            self.cozmo.wake()
            self.wait_for(lambda: self.service.orders.robot is not None)

    def wait_for(self, reached: Callable[[], bool]) -> float:
        return self.wait_within(WAIT, reached)

    def wait_within(self, seconds: float, reached: Callable[[], bool]) -> float:
        begin = time.perf_counter()
        while not reached():
            if time.perf_counter() - begin > seconds:
                self.fail(f"not reached within {seconds} s; log: {self.log.getvalue()}")
            time.sleep(0.002)
        return time.perf_counter() - begin

    def order(self, *argv: str) -> tuple[int, str, bytes]:
        err = io.StringIO()
        out = self.stdout
        out.seek(0)
        out.truncate()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = command_line.main(list(argv), str(self.path))
        out.flush()
        out.buffer.seek(0)
        data = out.buffer.read()
        if argv[:1] == ("look",):
            return code, err.getvalue().strip(), data
        return code, data.decode("utf-8").strip() + err.getvalue().strip(), b""

    def order_in_background(self, command: str, argument: str) -> Background:
        return Background(str(self.path), command, argument)

    def put(self, x: float, y: float, degrees: float) -> None:
        self.cozmo.lift()
        self.wait_for(lambda: self.robot.lifted)
        self.cozmo.put_down(x, y, degrees)
        self.wait_for(lambda: not self.robot.lifted)

    @property
    def robot(self) -> Robot:
        return self.service.orders.robot

    def roll(self, command: str, argument: str) -> Background:
        order = self.order_in_background(command, argument)
        self.wait_for(lambda: self.world.rolling)
        return order

    def docks(self) -> bool:
        return self.world.speed < 0.0 and not self.cozmo.streaming

    def shows(self, face: str) -> bool:
        pixels = [int(pixel > 0) for pixel in faces.draw(face).get_flattened_data()]
        return list(ImageDecoder(self.cozmo.screen).decode()) == pixels

    def leave_charger(self) -> None:
        code, sentence, _ = self.order("drive", "300")
        self.assertEqual(code, 0, sentence)

    def hear_where_it_stands(self) -> None:
        heard = self.robot.last_report
        self.wait_for(lambda: self.robot.last_report > heard)

    def stop_on_the_ramp(self) -> None:
        order = self.roll("drive", "200")
        self.wait_for(lambda: self.world.edge)
        self.assertEqual(self.order("stop")[0], 0)
        self.assertFalse(order.result().ok)


class Background(threading.Thread):
    def __init__(self, path: str, command: str, argument: str) -> None:
        super().__init__(daemon=True)
        self._order = (path, command, argument)
        self.answer: Answer | None = None
        self.start()

    def run(self) -> None:
        self.answer = command_line.ask(*self._order, 120.0)

    def result(self) -> Answer:
        self.join(120.0)
        return self.answer
