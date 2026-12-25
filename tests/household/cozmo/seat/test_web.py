import collections
import contextlib
import http.client
import json
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import unittest

from walle_cozmo.seat.web import document, server, settings

from ._driver import STILL
from ._web import CODE, WebHousehold

SECOND = 1.0


GOOD = {"address": "127.0.0.1", "port": 8095, "hosts": ["cozmo.example.org", "127.0.0.1:8095", "[::1]:8095"]}


class TestSettings(unittest.TestCase):
    def test_good_settings_are_read(self) -> None:
        read = settings.parse(GOOD, "test")
        self.assertEqual((read.address, read.port), ("127.0.0.1", 8095))
        self.assertIn("cozmo.example.org", read.hosts)

    def test_wrong_settings_name_what_is_wrong(self) -> None:
        for name, value in (
            ("address", "localhost"),
            ("address", None),
            ("address", "0.0.0.0"),
            ("address", "::"),
            ("address", "192.168.7.20"),
            ("port", "8095"),
            ("port", 70000),
            ("port", True),
            ("hosts", []),
            ("hosts", "cozmo"),
            ("hosts", ["Cozmo.example.org"]),
            ("hosts", ["https://cozmo.example.org"]),
            ("hosts", ["*"]),
        ):
            with self.subTest(name=name, value=value), self.assertRaisesRegex(settings.SettingsError, name):
                settings.parse({**GOOD, name: value}, "test")
        for data in ([], {}, {**GOOD, "more": 1}):
            with self.subTest(data=data), self.assertRaises(settings.SettingsError):
                settings.parse(data, "test")


class TestDocument(unittest.TestCase):
    def test_the_page_is_one_file_that_loads_nothing_from_elsewhere(self) -> None:
        built = document.build()
        page = built.body.decode()
        self.assertEqual(re.findall(r"https?://|@import|url\(|<script src|<link rel=\"stylesheet", page), [])
        self.assertNotIn("unsafe", built.policy)
        self.assertIn("default-src 'none'", built.policy)
        self.assertEqual(built.policy.count("sha256-"), 2)


class TestLine(WebHousehold):
    def test_it_drives_and_everybody_can_see_the_state(self) -> None:
        self.rolling_driver()
        status, body, headers = self.get("/state")
        state = json.loads(body)
        self.assertEqual((status, state["seat"], state["robot"]), (200, "taken", "awake"))
        self.assertNotIn("key", state)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_a_second_page_gets_no_seat_and_steers_nothing(self) -> None:
        driver = self.web_driver(450.0, 350.0, 0.0)
        status, state = self.post("/seat", "page", {})
        self.assertEqual((status, state["seat"]), (409, "taken"))
        for key in ("page", "x" * 32, driver.key[:-1], "é"):
            status, _ = self.post("/wish", key, {"seen": driver.state["tick"], "wish": {**STILL, "ahead": 1}})
            self.assertEqual(status, 410)
        time.sleep(0.3)
        self.assertFalse(self.world.rolling)
        self.assertEqual(driver.say("wish", STILL), 200)

    def test_everybody_can_stop(self) -> None:
        self.rolling_driver()
        status, answer = self.post("/stop", "page", {})
        self.assertEqual((status, answer["ok"]), (200, True))
        time.sleep(0.5)
        self.assertFalse(self.world.rolling)

    def test_the_seat_is_free_after_leaving(self) -> None:
        driver = self.web_driver(450.0, 350.0, 0.0)
        driver.say("leave", True)
        self.wait_for(lambda: self.order("face", "happy")[0] == 0)
        self.assertEqual(driver.say("wish", STILL), 410)

    def test_without_the_service_it_says_so_and_comes_back(self) -> None:
        self.path.rename(self.folder / "away")
        time.sleep(0.3)
        self.assertEqual(self.get("/state")[0], 502)
        self.assertEqual(self.post("/seat", "page", {})[0], 502)
        self.assertEqual(self.post("/stop", "page", {})[0], 502)
        self.assertEqual(self.get("/picture")[0], 502)
        (self.folder / "away").rename(self.path)
        self.assertEqual(self.get("/state")[0], 200)

    def test_it_says_what_is_wrong_and_ends(self) -> None:
        for arguments in ([], [str(self.folder / "none.json"), str(self.path)]):
            command = [sys.executable, "-S", "-m", "walle_cozmo.seat.web", *arguments]
            ended = subprocess.run(command, env={"PYTHONPATH": str(CODE)}, capture_output=True, timeout=20, check=False)
            self.assertGreater(ended.returncode, 0)
            self.assertNotIn(b"Traceback", ended.stderr)
            self.assertTrue(ended.stderr.strip())


class TestEnding(WebHousehold):
    def test_a_killed_web_service_ends_the_motion_and_frees_the_seat(self) -> None:
        self.rolling_driver()
        self.web.send_signal(signal.SIGKILL)
        self.assertLess(self.seconds_until_still(), SECOND)
        self.wait_for(lambda: self.order("drive", "50")[0] == 0)
        self.web.wait()
        self.start_web()
        self.assertEqual(self.get("/state")[0], 200)

    def test_a_web_service_that_hangs_ends_the_motion(self) -> None:
        driver = self.rolling_driver()
        self.web.send_signal(signal.SIGSTOP)
        self.addCleanup(self.web.send_signal, signal.SIGCONT)
        self.assertLess(self.seconds_until_still(), SECOND)
        time.sleep(1.5)
        self.assertFalse(self.world.rolling)
        driver.hold()
        self.web.send_signal(signal.SIGCONT)
        time.sleep(1.0)
        self.assertFalse(self.world.rolling)

    def test_a_page_that_falls_silent_ends_the_motion(self) -> None:
        driver = self.rolling_driver()
        driver.fall_silent()
        self.assertLess(self.seconds_until_still(), SECOND)


class TestForeigners(WebHousehold):
    def wish(self) -> bytes:
        return json.dumps({"seen": self.driver.state["tick"], "wish": {**STILL, "ahead": 1}}).encode()

    def test_a_foreign_page_moves_nothing(self) -> None:
        self.driver = self.web_driver(450.0, 350.0, 0.0)
        good = self.own_headers(self.driver.key, self.wish())
        changes = {
            "a foreign origin": {"Origin": "https://evil.example"},
            "an origin that begins like ours": {"Origin": f"http://{self.host}.evil.example"},
            "no origin": {"Origin": None},
            "the origin null": {"Origin": "null"},
            "https for our name, but another host": {"Origin": "https://cozmo.example.org"},
            "a foreign host": {"Host": "evil.example", "Origin": "https://evil.example"},
            "no host": {"Host": None},
            "our name without https": {"Host": "cozmo.example.org", "Origin": "http://cozmo.example.org"},
            "no header of our own": {"X-Cozmo": None},
            "an empty header": {"X-Cozmo": ""},
            "a form": {"Content-Type": "text/plain"},
            "another site": {"Sec-Fetch-Site": "cross-site"},
            "a neighbour": {"Sec-Fetch-Site": "same-site"},
            "no length": {"Content-Length": None},
            "a wrong length": {"Content-Length": "-1"},
            "a length in words": {"Content-Length": "٣"},
            "chunks": {"Transfer-Encoding": "chunked"},
        }
        for path in ("/wish", "/stop", "/seat"):
            for name, change in changes.items():
                with self.subTest(name, path=path):
                    body = self.wish()
                    headers = {**good, "Content-Length": str(len(body)), **change}
                    headers = {key: value.encode() for key, value in headers.items() if value is not None}
                    status, _, _ = self.ask("POST", path, headers, body)
                    self.assertIn(status, (400, 403, 411, 415, 421))
                    self.assertFalse(self.world.rolling)
        self.assertEqual(self.driver.say("wish", STILL), 200)

    def test_https_under_our_name_is_let_in(self) -> None:
        headers = self.own_headers("page", b"{}") | {"Host": "cozmo.example.org", "Origin": "https://cozmo.example.org"}
        self.assertEqual(self.ask("POST", "/stop", headers, b"{}")[0], 200)

    def test_a_foreign_page_reads_nothing(self) -> None:
        for path in ("/state", "/picture", "/actions"):
            for site in ("cross-site", "same-site"):
                with self.subTest(path=path, site=site):
                    status, _, headers = self.ask("GET", path, {"Host": self.host, "Sec-Fetch-Site": site}, b"")
                    self.assertEqual(status, 403)
                    self.assertEqual(headers["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertEqual(self.ask("GET", "/", {"Host": "evil.example"}, b"")[0], 421)
        self.assertEqual(self.ask("GET", "/", {"Host": self.host, "Sec-Fetch-Site": "cross-site"}, b"")[0], 200)

    def test_other_ways_in_are_closed(self) -> None:
        for method, path in (("GET", "/wish"), ("GET", "/../settings"), ("GET", "/etc/passwd"), ("POST", "/state")):
            with self.subTest(method=method, path=path):
                self.assertEqual(self.ask(method, path, self.own_headers("page", b""), b"")[0], 404)
        for method in ("PUT", "OPTIONS", "DELETE", "<script>"):
            with self.subTest(method=method):
                status, body, _ = self.ask(method, "/", {"Host": self.host}, b"")
                self.assertEqual(status, 501)
                self.assertTrue(json.loads(body)["why"])

    def test_a_wrong_wish_is_refused_and_the_robot_stands(self) -> None:
        for body in (
            b'{"seen": 1, "wish": {"ahead": 5, "turn": 0, "head": 0, "lift": 0, "fast": false}}',
            b'{"seen": 1, "wish": {"ahead": 1e999, "turn": 0, "head": 0, "lift": 0, "fast": false}}',
            b'{"seen": 1, "drive": 500}',
            b'{"seen": 1, "say": "%s"}' % (b"x" * 201),
            b'{"seen": 1, "say": "\\ud800\\u200b"}',
            b'{"seen": 1, "say": "%s"}' % ("😀" * 900).encode(),
            b"[" * 4096,
            b"\xff\xfe",
            b"",
        ):
            with self.subTest(body=body[:50]):
                driver = self.rolling_driver()
                driver.fall_silent()
                status, _, _ = self.ask("POST", "/wish", self.own_headers(driver.key, body), body)
                self.assertEqual(status, 400)
                self.assertLess(self.seconds_until_still(), 0.2)
                self.assertEqual(driver.say("wish", STILL), 200)
                self.assertEqual(driver.say("leave", True), 200)
                self.wait_for(lambda: self.order("face", "happy")[0] == 0)

    def test_a_body_that_is_too_large_is_not_even_read(self) -> None:
        self.driver = self.web_driver(450.0, 350.0, 0.0)
        for length in ("4097", "1000000000000", "9" * 400):
            headers = {**self.own_headers(self.driver.key, b""), "Content-Length": length}
            self.assertEqual(self.ask("POST", "/wish", headers, b"")[0], 413)


class TestCrowd(WebHousehold):
    def connect(self) -> socket.socket:
        guest = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        self.addCleanup(guest.close)
        return guest

    def test_a_hundred_connections_do_not_push_the_driver_out(self) -> None:
        self.rolling_driver()
        crowd = [self.connect() for _ in range(100)]
        for guest in crowd[::2]:
            guest.sendall(b"POST /wish HTTP/1.1\r\nHost: x\r\nX-Slow: ")
        rolls = self.during(2.0, lambda: self.world.rolling)
        self.assertGreater(sum(rolls) / len(rolls), 0.95)
        self.assertLessEqual(self.threads(), server.MAX_CONNECTIONS + 5)
        self.assertEqual(self.post("/stop", "page", {})[0], 200)

    def threads(self) -> int:
        return self.process("Threads")

    def process(self, name: str) -> int:
        with open(f"/proc/{self.web.pid}/status", encoding="ascii") as status:
            return int(re.search(rf"{name}:\s+(\d+)", status.read())[1])

    def test_giant_headers_fill_no_memory(self) -> None:
        self.rolling_driver()
        before = self.process("VmRSS")
        giants = [self.connect() for _ in range(30)]
        for guest in giants:
            with contextlib.suppress(OSError):
                guest.sendall(
                    b"GET /state HTTP/1.1\r\n" + b"".join(b"X-%d: %b\r\n" % (n, b"a" * 65000) for n in range(60))
                )
        self.assertLess(self.process("VmHWM") - before, 30_000)
        self.assertTrue(self.world.rolling)
        self.assertEqual(self.get("/state")[0], 200)

    def test_stop_gets_through_a_flood(self) -> None:
        self.rolling_driver()
        over, kept = threading.Event(), collections.deque(maxlen=45)
        line = f"GET / HTTP/1.1\r\nHost: {self.host}\r\n\r\n".encode() * 500

        def flood() -> None:
            while not over.is_set():
                with contextlib.suppress(OSError):
                    guest = socket.create_connection(("127.0.0.1", self.port), 1)
                    kept.append(guest)
                    guest.sendall(line)

        crowd = [threading.Thread(target=flood) for _ in range(6)]
        for guest in crowd:
            guest.start()
        time.sleep(0.5)
        try:
            answers = self.during(5.0, self.stops)
        finally:
            over.set()
            for guest in crowd:
                guest.join()
            for guest in kept:
                guest.close()
        self.assertGreater(sum(answers) / len(answers), 0.9, answers)

    def stops(self) -> bool:
        with contextlib.suppress(OSError, http.client.HTTPException, ValueError):
            return self.post("/stop", "page", {})[0] == 200
        return False

    def test_a_hundred_requests_at_once_get_an_answer(self) -> None:
        answers = []

        def ask() -> None:
            try:
                answers.append(self.get("/state")[0])
            except OSError:
                answers.append(0)

        crowd = [threading.Thread(target=ask) for _ in range(100)]
        for guest in crowd:
            guest.start()
        for guest in crowd:
            guest.join()
        self.assertEqual(len(answers), 100)
        self.assertGreater(answers.count(200), 30)
        self.assertEqual(self.get("/state")[0], 200)


class TestPicture(WebHousehold):
    def stream(self) -> socket.socket:
        guest = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        self.addCleanup(guest.close)
        guest.sendall(f"GET /picture?1 HTTP/1.1\r\nHost: {self.host}\r\n\r\n".encode())
        return guest

    @staticmethod
    def rest(stream: socket.socket) -> bytes:
        data = b""
        while part := stream.recv(65536):
            data += part
        return data

    def parts(self, stream: socket.socket, enough: int) -> list[bytes]:
        data = b""
        while data.count(b"Content-Length") < enough:
            part = stream.recv(65536)
            if not part:
                break
            data += part
        return data.split(b"--picture\r\n")[1:]

    def test_the_pictures_come_one_after_the_other(self) -> None:
        self.web_driver(450.0, 350.0, 180.0)
        parts = self.parts(self.stream(), 5)
        head, _, picture = parts[0].partition(b"\r\n\r\n")
        size = int(re.search(rb"Content-Length: (\d+)", head)[1])
        self.assertEqual((picture[:2], len(picture)), (b"\xff\xd8", size + 2))

    def test_guests_end_the_stream_with_a_blank_picture(self) -> None:
        self.rolling_driver()
        stream = self.stream()
        self.parts(stream, 5)
        self.set_state("guest")
        begin = time.monotonic()
        rest = self.rest(stream)
        self.assertLess(time.monotonic() - begin, SECOND)
        self.assertGreater(rest.find(b"image/gif"), rest.rfind(b"image/jpeg"))
        self.assertTrue(self.world.rolling)
        self.assertFalse(self.cozmo.streaming)

    def test_the_camera_goes_off_with_the_last_viewer(self) -> None:
        self.web_driver(450.0, 350.0, 180.0)
        first, second = self.stream(), self.stream()
        self.parts(first, 3)
        self.parts(second, 3)
        first.close()
        time.sleep(0.5)
        self.assertTrue(self.cozmo.streaming)
        second.close()
        self.wait_within(2 * SECOND, lambda: not self.cozmo.streaming)

    def test_only_a_few_can_watch(self) -> None:
        self.web_driver(450.0, 350.0, 180.0)
        for stream in [self.stream() for _ in range(server.MAX_VIEWERS)]:
            self.parts(stream, 1)
        self.assertEqual(self.get("/picture")[0], 503)
