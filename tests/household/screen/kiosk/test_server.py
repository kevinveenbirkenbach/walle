from __future__ import annotations

import http.client
import json
import os
import subprocess
import tempfile
import time
import tracemalloc
import unittest
import unittest.mock
from collections.abc import Callable
from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path

from scripts.household.screen import control
from scripts.household.screen.kiosk import photos, server
from tests.household.screen import _bench as bench

PAGE = bench.REPO / "inner" / "screen"
NOBODY = 65534


class Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []
        self.inline: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        self.found.extend(values[name] for name in ("src", "href") if values.get(name))
        self.inline.extend(name for name in values if name == "style" or name.startswith("on"))
        if tag == "script" and "src" not in values:
            self.inline.append(tag)
        if tag == "style":
            self.inline.append(tag)


class Served(unittest.TestCase):
    page = ""

    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        changes = {"SCREEN_PAGE_DIR": self.page} if self.page else {}
        self.box = bench.box(self.folder, changes)
        self.now = time.time()
        self.server = server.serve(self.box, lambda: self.now)
        self.addCleanup(server.close, self.server)

    def get(self, path: str) -> tuple[int, dict[str, str], bytes]:
        link = http.client.HTTPConnection(server.HOST, self.box.port, timeout=5)
        self.addCleanup(link.close)
        link.request("GET", path)
        answer = link.getresponse()
        return answer.status, {key.lower(): value for key, value in answer.getheaders()}, answer.read()

    def stream(self) -> http.client.HTTPResponse:
        self.link = http.client.HTTPConnection(server.HOST, self.box.port, timeout=5)
        self.addCleanup(self.link.close)
        self.link.request("GET", "/events")
        return self.link.getresponse()

    def frame(self, answer: http.client.HTTPResponse) -> dict[str, object]:
        while True:
            line = answer.readline().decode("utf-8")
            if line.startswith("data: "):
                return json.loads(line.removeprefix("data: "))
            self.assertTrue(line, "the event stream ended")


class Frames(Served):
    def test_first_frame_is_the_idle_face(self) -> None:
        first = self.frame(self.stream())
        self.assertEqual((first["show"], first["state"], first["card"], first["blank"]), ("face", "idle", "", False))

    def test_new_state_reaches_the_page_within_a_second(self) -> None:
        events = self.stream()
        self.frame(events)
        started = time.monotonic()
        bench.state(self.box, {"state": "listening", "since": "2026-01-01T10:00:00Z", "by": "ears"})
        self.assertEqual(self.frame(events)["state"], "listening")
        self.assertLess(time.monotonic() - started, 1.0)

    def test_broken_state_file_shows_idle(self) -> None:
        bench.state(self.box, {"state": "speaking", "since": "a", "by": "voice"})
        events = self.stream()
        self.assertEqual(self.frame(events)["state"], "speaking")
        self.box.state_file.write_text("{", encoding="utf-8")
        self.assertEqual(self.frame(events)["state"], "idle")

    def test_switch_and_card_reach_the_page(self) -> None:
        events = self.stream()
        self.frame(events)
        control.update(self.box.run_dir, lambda current: control.with_card(replace(current, show="photos"), "Hello", "", self.now + 30))
        shown = self.frame(events)
        self.assertEqual((shown["show"], shown["card"]), ("photos", "Hello"))

    def test_missing_control_file_shows_the_face(self) -> None:
        (self.box.run_dir / control.FILE_NAME).unlink()
        self.assertEqual(self.frame(self.stream())["show"], "face")

    def test_health_counts_the_listening_pages(self) -> None:
        self.assertEqual(json.loads(self.get("/health")[2])["viewers"], 0)
        events = self.stream()
        self.frame(events)
        self.assertEqual(json.loads(self.get("/health")[2])["viewers"], 1)
        events.close()
        self.link.close()
        deadline = time.monotonic() + 2
        while json.loads(self.get("/health")[2])["viewers"] and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(json.loads(self.get("/health")[2])["viewers"], 0)


class Files(Served):
    def setUp(self) -> None:
        super().setUp()
        (self.box.page_dir / "index.html").write_text("<p>face</p>", encoding="utf-8")
        (self.box.page_dir / "notes.txt").write_text("private", encoding="utf-8")
        (self.box.page_dir / ".secret.js").write_text("private", encoding="utf-8")
        (self.box.photos_dir / "one.png").write_bytes(b"\x89PNG one")
        (self.box.photos_dir / "diary.txt").write_text("private", encoding="utf-8")
        (self.folder / "outside.png").write_bytes(b"outside")
        control.update(self.box.run_dir, lambda current: replace(current, show="photos"))

    def test_root_is_the_page_with_a_policy_that_allows_this_box_only(self) -> None:
        status, headers, body = self.get("/")
        self.assertEqual((status, body), (200, b"<p>face</p>"))
        policy = dict(part.strip().split(" ", 1) for part in headers["content-security-policy"].split(";"))
        self.assertEqual(policy["default-src"], "'none'")
        for rule, value in policy.items():
            self.assertIn(value, ("'none'", "'self'"), rule)
        self.assertEqual(headers["x-content-type-options"], "nosniff")

    def test_photo_is_served_with_its_kind(self) -> None:
        status, headers, body = self.get("/photo/one.png")
        self.assertEqual((status, headers["content-type"], body), (200, "image/png", b"\x89PNG one"))

    def test_photo_list_names_pictures_only(self) -> None:
        rows = json.loads(self.get("/photos.json")[2])
        self.assertEqual([row["name"] for row in rows], ["one.png"])
        self.assertRegex(rows[0]["date"], r"^\d{4}-\d{2}-\d{2}$")

    def test_missing_photo_folder_gives_an_empty_list(self) -> None:
        (self.box.photos_dir / "one.png").unlink()
        (self.box.photos_dir / "diary.txt").unlink()
        self.box.photos_dir.rmdir()
        self.assertEqual(json.loads(self.get("/photos.json")[2]), [])

    def test_nothing_outside_the_two_folders_is_served(self) -> None:
        paths = (
            "/notes.txt",
            "/.secret.js",
            "/photo/diary.txt",
            "/photo/../outside.png",
            "/photo/..%2foutside.png",
            "/photo/%2e%2e/outside.png",
            "/../outside.png",
            "/..%2f..%2f..%2fetc%2fpasswd",
            "/photo//etc/passwd",
            "/photo/",
            "/run/control.json",
            "/nowhere.html",
        )
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[0], 404)

    def test_link_in_the_photo_folder_is_never_followed(self) -> None:
        (self.box.photos_dir / "holiday.png").symlink_to(self.folder / "outside.png")
        self.assertEqual(self.get("/photo/holiday.png")[0], 404)
        self.assertEqual([row["name"] for row in json.loads(self.get("/photos.json")[2])], ["one.png"])

    def test_request_under_a_foreign_host_name_is_refused(self) -> None:
        port = self.server.server_address[1]
        for host in ("films.example", f"films.example:{port}", f"localhost:{port}"):
            with self.subTest(host=host):
                link = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                self.addCleanup(link.close)
                link.putrequest("GET", "/photos.json", skip_host=True)
                link.putheader("Host", host)
                link.endheaders()
                self.assertEqual(link.getresponse().status, 403)

    def test_server_listens_on_this_box_only(self) -> None:
        self.assertEqual(self.server.server_address[0], "127.0.0.1")


class Callers(Served):
    def setUp(self) -> None:
        super().setUp()
        (self.box.photos_dir / "one.png").write_bytes(b"\x89PNG one")
        control.update(self.box.run_dir, lambda current: replace(current, show="photos", card="Dinner", card_until=self.now + 60))

    def owned(self, owner: int | None) -> Callable[[tuple[str, int], str, int], int | None]:
        return lambda peer, host, port: owner

    def test_kiosk_user_is_found_in_the_socket_table_and_served(self) -> None:
        self.assertEqual(self.get("/photos.json")[0], 200)
        self.assertEqual(self.get("/photo/one.png")[0], 200)
        self.assertEqual(self.frame(self.stream())["card"], "Dinner")

    def test_another_user_of_the_box_gets_no_photo_no_list_and_no_message(self) -> None:
        for owner in (os.getuid() + 1, 65534, None):
            self.server.site.who = self.owned(owner)
            for path in ("/photos.json", "/photo/one.png", "/events"):
                with self.subTest(owner=owner, path=path):
                    status, _, body = self.get(path)
                    self.assertEqual(status, 403)
                    self.assertNotIn(b"one.png", body)
                    self.assertNotIn(b"Dinner", body)

    def test_the_real_lookup_tells_a_caller_from_the_user_of_the_page_server(self) -> None:
        mine = os.getuid()
        with unittest.mock.patch.object(server.os, "getuid", return_value=mine + 1):
            for path in ("/photos.json", "/photo/one.png", "/events"):
                with self.subTest(path=path):
                    self.assertEqual(self.get(path)[0], 403)
        self.assertEqual(self.get("/photos.json")[0], 200)

    def curl(self, path: str, user: int) -> bytes:
        address = f"http://{server.HOST}:{self.box.port}{path}"
        command = ["curl", "--silent", "--noproxy", "*", "--max-time", "5", "--write-out", "\n%{http_code}", address]
        return subprocess.run(command, user=user, capture_output=True, check=False).stdout

    @unittest.skipUnless(os.geteuid() == 0, "needs root to act as somebody else")
    def test_another_user_gets_neither_frames_nor_a_photo_by_the_real_lookup(self) -> None:
        self.assertTrue(self.curl("/photos.json", os.getuid()).endswith(b"200"))
        for path in ("/photos.json", "/photo/one.png", "/events"):
            with self.subTest(path=path):
                said = self.curl(path, NOBODY)
                self.assertTrue(said.endswith(b"403"), said)
                for secret in (b"PNG one", b"one.png", b"Dinner"):
                    self.assertNotIn(secret, said)

    def test_the_question_goes_to_the_table_with_the_callers_own_port(self) -> None:
        asked: list[tuple[tuple[str, int], str, int]] = []
        self.server.site.who = lambda peer, host, port: asked.append((peer, host, port))
        link = http.client.HTTPConnection(server.HOST, self.box.port, timeout=5)
        self.addCleanup(link.close)
        link.connect()
        mine = link.sock.getsockname()
        link.request("GET", "/photos.json")
        link.getresponse().read()
        self.assertEqual(asked, [(mine, server.HOST, self.box.port)])

    def test_health_and_the_picture_count_stay_open_and_name_nothing(self) -> None:
        self.server.site.who = lambda peer, host, port: None
        self.assertEqual(self.get("/health")[0], 200)
        status, _, body = self.get("/pictures")
        self.assertEqual((status, json.loads(body)), (200, {"count": 1}))
        (self.box.page_dir / "index.html").write_text("<p>face</p>", encoding="utf-8")
        self.assertEqual(self.get("/")[0], 200)


class Showing(Served):
    def setUp(self) -> None:
        super().setUp()
        (self.box.photos_dir / "one.png").write_bytes(b"\x89PNG one")

    def put(self, **changes: object) -> None:
        control.update(self.box.run_dir, lambda current: replace(current, **changes))

    def served(self) -> list[int]:
        return [self.get(path)[0] for path in ("/photos.json", "/photo/one.png")]

    def test_photos_leave_the_page_server_only_while_the_photo_show_is_on(self) -> None:
        for word in ("face", "off", "films", "games"):
            with self.subTest(word=word):
                self.put(show=word)
                self.assertEqual(self.served(), [404, 404])
        self.put(show="photos")
        self.assertEqual(self.served(), [200, 200])

    def test_guest_mode_closes_the_photos_until_they_are_asked_for_in_that_visit(self) -> None:
        self.put(show="photos")
        bench.state(self.box, {"state": "guest", "since": "2026-01-01T10:00:00Z", "by": "ears"})
        self.assertEqual(self.served(), [404, 404])
        self.assertEqual(self.frame(self.stream())["show"], "face")
        self.put(guests="2026-01-01T10:00:00Z")
        self.assertEqual(self.served(), [200, 200])
        bench.state(self.box, {"state": "guest", "since": "2026-02-02T10:00:00Z", "by": "ears"})
        self.assertEqual(self.served(), [404, 404])
        bench.state(self.box, {"state": "idle", "since": "2026-02-02T11:00:00Z", "by": "ears"})
        self.assertEqual(self.served(), [200, 200])


class Big(Served):
    def setUp(self) -> None:
        super().setUp()
        control.update(self.box.run_dir, lambda current: replace(current, show="photos"))

    def sparse(self, name: str, size: int) -> None:
        with (self.box.photos_dir / name).open("wb") as picture:
            picture.write(b"\xff\xd8\xff\xe0")
            picture.truncate(size)

    def length(self, path: str) -> tuple[int, int]:
        link = http.client.HTTPConnection(server.HOST, self.box.port, timeout=30)
        self.addCleanup(link.close)
        link.request("GET", path)
        answer = link.getresponse()
        total = 0
        while block := answer.read(65536):
            total += len(block)
        return answer.status, total

    def test_file_above_the_limit_is_neither_listed_nor_sent(self) -> None:
        self.sparse("huge.jpg", photos.LIMIT + 1)
        self.sparse("fine.jpg", photos.LIMIT)
        self.assertEqual([row["name"] for row in json.loads(self.get("/photos.json")[2])], ["fine.jpg"])
        self.assertEqual(self.length("/photo/huge.jpg")[0], 404)

    def test_big_picture_costs_the_page_server_little_memory(self) -> None:
        size = photos.LIMIT // 2
        self.sparse("big.jpg", size)
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        self.assertEqual(self.length("/photo/big.jpg"), (200, size))
        self.assertLess(tracemalloc.get_traced_memory()[1], size // 8)


class RealPage(Served):
    page = str(PAGE)

    def test_page_loads_every_part_from_this_box(self) -> None:
        status, _, body = self.get("/")
        self.assertEqual(status, 200)
        links = Links()
        links.feed(body.decode("utf-8"))
        self.assertGreater(len(links.found), 3)
        for link in links.found:
            with self.subTest(link=link):
                self.assertNotIn("/", link)
                self.assertEqual(self.get(f"/{link}")[0], 200)

    def test_page_holds_nothing_its_policy_would_refuse(self) -> None:
        links = Links()
        links.feed(self.get("/")[2].decode("utf-8"))
        self.assertEqual(links.inline, [])

    def test_no_part_of_the_page_names_an_outside_address(self) -> None:
        for part in sorted(PAGE.iterdir()):
            with self.subTest(part=part.name):
                text = part.read_text(encoding="utf-8")
                self.assertNotIn("://", text)
                self.assertNotIn("url(", text)
                self.assertNotIn("@import", text)


if __name__ == "__main__":
    unittest.main()
