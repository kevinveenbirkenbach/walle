from __future__ import annotations

import contextlib
import http.client
import json
import socket
import threading
import time
from collections.abc import Callable
from pathlib import Path

from walle_cozmo import post

from ..service._household import Household

STILL = {"ahead": 0.0, "turn": 0.0, "head": 0.0, "lift": 0.0, "fast": False}
PERIOD = 0.1


def talk(path: Path, order: str) -> socket.socket:
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    connection.settimeout(10.0)
    connection.connect(str(path))
    post.send_order(connection, order, "")
    return connection


class Hand:
    def __init__(self) -> None:
        self._wish = dict(STILL)
        self._quit = threading.Event()
        self._thread: threading.Thread | None = None

    def say(self, kind: str, value: object) -> object:
        raise NotImplementedError

    def hold(self, **sticks: float) -> None:
        self._wish = {**STILL, **sticks}
        if self._thread is None:
            self._thread = threading.Thread(target=self._send, daemon=True)
            self._thread.start()

    def let_go(self) -> None:
        self.hold()
        time.sleep(PERIOD)
        self.say("wish", STILL)
        time.sleep(PERIOD)

    def _send(self) -> None:
        while not self._quit.wait(PERIOD):
            with contextlib.suppress(OSError, http.client.HTTPException, ValueError):
                self.say("wish", self._wish)

    def fall_silent(self) -> None:
        self._quit.set()
        if self._thread:
            self._thread.join()

    def speak_again(self, **sticks: float) -> None:
        self._quit.clear()
        self._thread = None
        self.hold(**sticks)


class Driver(Hand):
    def __init__(self, path: Path) -> None:
        super().__init__()
        self.connection = talk(path, "seat")
        self._lock = threading.Lock()
        self._rest = b""
        self.state = self._hear()

    def _hear(self) -> dict:
        while b"\n" not in self._rest:
            part = self.connection.recv(65536)
            if not part:
                raise ConnectionError("the service ended the talk")
            self._rest += part
        line, _, self._rest = self._rest.partition(b"\n")
        return json.loads(line)

    def say(self, kind: str, value: object) -> dict:
        with self._lock:
            message = {"seen": self.state["tick"], kind: value}
            self.connection.sendall(json.dumps(message).encode() + b"\n")
            self.state = self._hear()
            return self.state

    def raw(self, line: bytes) -> dict:
        with self._lock:
            self.connection.sendall(line + b"\n")
            self.state = self._hear()
            return self.state

    def close(self) -> None:
        self.fall_silent()
        self.connection.close()


class Watcher:
    def __init__(self, path: Path) -> None:
        self.connection = talk(path, "watch")
        self.pictures = 0
        self.last = 0.0
        self.picture = b""
        self.dark = ""
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        with self.connection.makefile("rb") as stream, contextlib.suppress(OSError):
            for line in stream:
                head = json.loads(line)
                self.dark = head["dark"]
                if head["picture"]:
                    self.picture = stream.read(head["picture"])
                    self.last = time.monotonic()
                    self.pictures += 1

    def has_more_than(self, pictures: int) -> bool:
        return self.pictures > pictures

    def says_dark(self, word: str) -> bool:
        return self.dark == word

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self.connection.shutdown(socket.SHUT_RDWR)
        self._thread.join()
        self.connection.close()


class DrivenHousehold(Household):
    place = "floor"

    def watch(self) -> Watcher:
        watcher = Watcher(self.path)
        self.addCleanup(watcher.close)
        return watcher

    def sit_down(self) -> Driver:
        driver = Driver(self.path)
        self.addCleanup(driver.close)
        self.assertEqual(driver.state["seat"], "yours", driver.state)
        return driver

    def ready(self, x: float, y: float, degrees: float) -> Driver:
        self.put(x, y, degrees)
        driver = self.sit_down()
        self.wait_for(lambda: driver.say("wish", STILL).get("place") == "")
        driver.say("place", self.place)
        self.assertEqual(driver.state["place"], self.place)
        return driver

    def wait_until_done(self, driver: Driver, number: int) -> None:
        """Args:
            driver: who asked for something besides driving.
            number: which errand it was, counted from 1.
        """
        self.wait_for(lambda: driver.say("wish", STILL)["done"]["number"] == number)

    def wait_until_received(self, packet: str, before: int) -> None:
        self.wait_for(lambda: self.cozmo.received[packet] > before)

    def seconds_until_still(self) -> float:
        return self.wait_for(lambda: not self.world.rolling)

    def until_it_rolls(self) -> None:
        self.wait_for(lambda: self.world.rolling)

    def during(self, seconds: float, look: Callable[[], object]) -> list[object]:
        seen, ends = [], time.monotonic() + seconds
        while time.monotonic() < ends:
            seen.append(look())
            time.sleep(0.005)
        return seen
