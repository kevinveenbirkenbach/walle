from __future__ import annotations

import http.client
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import walle_cozmo

from ._driver import STILL, DrivenHousehold, Hand

CODE = Path(walle_cozmo.__file__).resolve().parents[1]
STUBS = Path(__file__).parents[1] / "stubs"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class WebDriver(Hand):
    def __init__(self, house: WebHousehold) -> None:
        super().__init__()
        self._house = house
        status, self.state = house.post("/seat", "page", {})
        self.status = status
        self.key = self.state.pop("key", "")

    def say(self, kind: str, value: object) -> int:
        status, state = self._house.post("/wish", self.key, {"seen": self.state["tick"], kind: value})
        self.state = state if "tick" in state else self.state
        return status


class WebHousehold(DrivenHousehold):
    def setUp(self) -> None:
        super().setUp()
        self.port = free_port()
        self.host = f"127.0.0.1:{self.port}"
        self.settings = self.folder / "web.json"
        self.settings.write_text(
            json.dumps({"address": "127.0.0.1", "port": self.port, "hosts": [self.host, "cozmo.example.org"]}),
            encoding="utf-8",
        )
        self.web_log = self.folder / "web.log"
        self.start_web()

    def start_web(self) -> None:
        started = self.said().count("the page waits")
        environment = {**os.environ, "PYTHONPATH": str(CODE), "PYTHONDONTWRITEBYTECODE": "1"}
        arguments = [sys.executable, "-S", str(STUBS / "_watched.py"), str(self.settings), str(self.path)]
        with self.web_log.open("ab") as log:
            self.web = subprocess.Popen(arguments, env=environment, stderr=log)
        self.addCleanup(self.web.wait)
        self.addCleanup(self.web.kill)
        self.wait_for(lambda: self.said().count("the page waits") > started)

    def said(self) -> str:
        return self.web_log.read_text(encoding="utf-8") if self.web_log.exists() else ""

    def tearDown(self) -> None:
        self.assertEqual(re.sub(r"the page waits on [0-9.]+ port [0-9]+\n", "", self.said()), "")
        super().tearDown()

    def ask(self, method: str, path: str, headers: dict[str, str], body: bytes) -> tuple[int, bytes, dict[str, str]]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for name, value in headers.items():
                connection.putheader(name, value)
            connection.endheaders(body)
            answer = connection.getresponse()
            return answer.status, answer.read(), dict(answer.getheaders())
        finally:
            connection.close()

    def get(self, path: str) -> tuple[int, bytes, dict[str, str]]:
        return self.ask("GET", path, {"Host": self.host}, b"")

    def own_headers(self, key: str, body: bytes) -> dict[str, str]:
        return {
            "Host": self.host,
            "Origin": f"http://{self.host}",
            "X-Cozmo": key,
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
        }

    def post(self, path: str, key: str, message: object) -> tuple[int, dict]:
        body = json.dumps(message).encode()
        status, answer, _ = self.ask("POST", path, self.own_headers(key, body), body)
        return status, json.loads(answer)

    def web_driver(self, x: float, y: float, degrees: float) -> WebDriver:
        self.put(x, y, degrees)
        driver = WebDriver(self)
        self.addCleanup(driver.fall_silent)
        self.assertEqual(driver.status, 200, driver.state)
        self.wait_for(lambda: driver.say("wish", STILL) == 200 and driver.state.get("place") == "")
        self.assertEqual(driver.say("place", self.place), 200)
        return driver

    def rolling_driver(self) -> WebDriver:
        driver = self.web_driver(450.0, 350.0, 0.0)
        driver.hold(ahead=0.5, turn=0.8)
        self.until_it_rolls()
        time.sleep(0.4)
        return driver
