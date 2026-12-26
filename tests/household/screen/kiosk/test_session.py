from __future__ import annotations

import contextlib
import io
import os
import signal
import subprocess
import sys
import time
import unittest
from collections.abc import Callable
from dataclasses import replace

from scripts.household.screen import control
from scripts.household.screen.kiosk import session
from tests.household.screen import _bench as bench

FILMS = "http://films.example:8096/web/"
GAMES = "https://games.example/"


class Browser:
    def __init__(self) -> None:
        self.returncode: int | None = None
        self.signals: list[str] = []

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.signals.append("terminate")
        self.returncode = -15

    def kill(self) -> None:
        self.signals.append("kill")
        self.returncode = -9

    def wait(self, timeout: float) -> int | None:
        return self.returncode


class Stage(unittest.TestCase):
    def setUp(self) -> None:
        self.box = bench.stage(self, {"SCREEN_FILMS_URL": FILMS, "SCREEN_GAMES_URL": GAMES, "SCREEN_HOSTS": "login.example,*.cdn.example"})
        self.now = 1000.0
        self.opened: list[list[str]] = []
        self.asked: list[str] = []
        self.browsers: list[Browser] = []
        self.up: bool | None = True
        self.ups: dict[str, bool | None] = {}
        self.viewers = 1
        self.typed: list[list[str]] = []
        hands = session.Hands(spawn=self.spawn, ask=self.ask, viewers=lambda: self.viewers, clock=lambda: self.now, press=self.typed.append)
        self.session = session.Session(self.box, hands)
        self.home = self.session.home

    def ask(self, url: str, seconds: int) -> Callable[[], bool | None]:
        self.asked.append(url)
        return lambda: self.ups[url] if url in self.ups else self.up

    def spawn(self, command: list[str]) -> Browser:
        self.opened.append(command)
        self.browsers.append(Browser())
        return self.browsers[-1]

    def steps(self, seconds: float) -> None:
        end = self.now + seconds
        while self.now < end:
            self.session.step()
            self.now += session.TICK

    def show(self, word: str) -> None:
        control.update(self.box.run_dir, lambda current: replace(control.to_face(current, time.time()), show=word))

    def on(self) -> control.Control:
        return control.read(self.box.run_dir)

    def pages(self) -> list[str]:
        return [command[-1] for command in self.opened]


class Journal(Stage):
    def test_journal_names_the_host_of_a_page_and_never_its_whole_address(self) -> None:
        lines = io.StringIO()
        with contextlib.redirect_stdout(lines):
            self.show("films")
            self.steps(5)
        self.assertEqual(self.pages(), [FILMS])
        self.assertIn("films.example", lines.getvalue())
        self.assertNotIn("/web/", lines.getvalue())


class ReturnToTheFace(Stage):
    def test_face_opens_in_one_browser(self) -> None:
        self.steps(30)
        self.assertEqual(self.pages(), [self.home])

    def killed(self) -> control.Control:
        self.steps(60)
        self.browsers[-1].returncode = -9
        self.steps(5)
        self.assertEqual(self.pages(), [self.home, self.home])
        self.assertIsNone(self.browsers[-1].returncode)
        return self.on()

    def test_killed_browser_comes_back_with_the_face_within_five_seconds(self) -> None:
        after = self.killed()
        self.assertEqual((after.show, after.card), ("face", ""))

    def test_browser_that_dies_on_a_film_brings_the_face_back_with_a_card(self) -> None:
        self.show("films")
        self.steps(60)
        self.browsers[-1].returncode = 1
        self.steps(5)
        self.assertEqual(self.pages(), [FILMS, self.home])
        self.assertEqual(self.on().show, "face")
        self.assertTrue(self.on().card)
        self.assertGreater(self.on().card_until, time.time())

    def test_browser_that_dies_on_the_photos_brings_the_face_back_with_a_card(self) -> None:
        self.show("photos")
        after = self.killed()
        self.assertEqual(after.show, "face")
        self.assertTrue(after.card)

    def test_browser_that_dies_while_the_screen_is_off_leaves_it_off(self) -> None:
        self.show("off")
        after = self.killed()
        self.assertEqual((after.show, after.card), ("off", ""))

    def test_switch_that_fails_at_the_kiosk_keeps_the_film_that_plays(self) -> None:
        self.show("films")
        self.steps(30)
        film = self.browsers[-1]
        self.ups[GAMES] = False
        self.show("games")
        self.steps(30)
        self.assertEqual(self.pages(), [FILMS])
        self.assertEqual(film.signals, [])
        self.assertEqual((self.on().show, self.on().card), ("films", ""))
        self.ups[GAMES] = True
        self.show("games")
        self.steps(5)
        self.assertEqual((self.pages(), self.on().show), ([FILMS, GAMES], "games"))

    def press(self, keys: str, age: float) -> None:
        control.update(self.box.run_dir, lambda current: replace(current, keys=keys, keys_at=time.time() - age))

    def test_keys_wait_until_the_page_had_time_to_load(self) -> None:
        self.show("films")
        self.steps(1)
        self.press("enter", 0.0)
        self.steps(2)
        self.assertEqual((self.typed, self.on().keys), ([], "enter"))
        self.steps(session.SETTLE_SECONDS)
        self.assertEqual((len(self.typed), self.on().keys), (1, ""))

    def test_second_request_waits_for_the_keyboard_and_a_page_switch_stops_it(self) -> None:
        keyboard = Browser()
        self.session.hands = replace(self.session.hands, press=lambda command: self.typed.append(command) or keyboard)
        self.show("films")
        self.steps(5)
        self.press("down down", 0.0)
        self.steps(2)
        self.press("enter", 0.0)
        self.steps(2)
        self.assertEqual((len(self.typed), self.on().keys), (1, "enter"))
        self.show("face")
        self.steps(2)
        self.assertEqual((keyboard.signals, len(self.typed)), (["terminate"], 1))

    def test_keys_for_a_page_that_did_not_open_never_reach_the_film(self) -> None:
        self.show("films")
        self.steps(5)
        self.ups[GAMES] = False
        self.show("games")
        self.press("enter", 0.0)
        self.steps(10)
        self.assertEqual((self.typed, self.on().show, self.on().keys), ([], "films", ""))

    def test_keys_asked_for_on_the_film_page_are_pressed_once(self) -> None:
        self.show("films")
        self.steps(5)
        self.press("tab back enter", 0.0)
        self.steps(30)
        self.assertEqual((len(self.typed), self.on().keys), (1, ""))
        self.assertEqual(self.typed[0][0], "wtype")
        self.assertEqual([word for word in self.typed[0] if word in ("Tab", "Return")], ["Tab", "Tab", "Return"])
        self.press("enter", 0.0)
        self.steps(5)
        self.assertEqual(len(self.typed), 2)

    def test_keys_that_waited_too_long_or_stood_there_at_the_start_are_never_pressed(self) -> None:
        self.show("films")
        self.press("enter", 0.0)
        self.steps(30)
        self.assertEqual(self.typed, [])
        self.press("enter", session.KEY_SECONDS + 5)
        self.steps(5)
        self.assertEqual(self.typed, [])

    def test_keys_never_reach_the_face_or_a_page_that_is_still_asked_for(self) -> None:
        self.steps(5)
        self.press("enter", 0.0)
        self.steps(5)
        self.up = None
        self.show("films")
        self.steps(2)
        self.press("enter", 0.0)
        self.steps(2)
        self.assertEqual(self.typed, [])

    def test_film_that_stops_answering_brings_the_face_back_with_a_card(self) -> None:
        self.show("games")
        self.steps(60)
        self.assertEqual(self.pages(), [GAMES])
        self.up = False
        self.steps(session.CHECK_SECONDS * (session.MISSES + 1))
        self.assertEqual(self.pages(), [GAMES, self.home])
        self.assertEqual(self.on().show, "face")
        self.assertTrue(self.on().card)

    def test_one_missed_answer_keeps_the_film(self) -> None:
        self.show("films")
        self.steps(30)
        self.up = False
        self.steps(session.CHECK_SECONDS)
        self.up = True
        self.steps(session.CHECK_SECONDS * 5)
        self.assertEqual(self.pages(), [FILMS])
        self.assertEqual(self.on().show, "films")

    def test_dead_film_address_is_never_opened_when_the_kiosk_starts_on_it(self) -> None:
        self.show("films")
        self.up = False
        self.steps(10)
        self.assertEqual(self.pages(), [self.home])
        self.assertEqual(self.on().show, "face")
        self.assertTrue(self.on().card)

    def test_slow_answer_never_holds_the_session_up(self) -> None:
        self.show("films")
        self.steps(30)
        self.up = None
        self.steps(session.CHECK_SECONDS + 2)
        self.assertEqual(self.pages(), [FILMS])
        self.browsers[-1].returncode = -9
        self.steps(3)
        self.assertEqual(self.pages(), [FILMS, self.home])
        self.assertEqual(self.on().show, "face")

    def test_switch_made_while_the_film_was_asked_is_kept(self) -> None:
        self.show("films")
        self.steps(30)
        self.ups = {FILMS: None, GAMES: True}
        self.steps(session.CHECK_SECONDS + 2)
        self.show("games")
        self.ups[FILMS] = False
        self.steps(session.CHECK_SECONDS * (session.MISSES + 2))
        self.assertEqual(self.pages(), [FILMS, GAMES])
        self.assertEqual((self.on().show, self.on().card), ("games", ""))

    def test_film_that_fails_under_an_alarm_keeps_the_alarm_on_the_face(self) -> None:
        self.show("films")
        self.steps(30)
        until = time.time() + 600
        control.update(self.box.run_dir, lambda current: control.with_card(current, "Leave the house", "fire", until))
        self.browsers[-1].returncode = 1
        self.steps(5)
        self.assertEqual(self.pages(), [FILMS, self.home])
        self.assertEqual((self.on().show, self.on().card, self.on().alarm, self.on().card_until), ("face", "Leave the house", "fire", until))

    def test_film_address_is_asked_before_the_browser_opens_it(self) -> None:
        self.show("games")
        self.up = None
        self.steps(3)
        self.assertEqual((self.pages(), self.asked), ([], [GAMES]))
        self.up = True
        self.steps(2)
        self.assertEqual(self.pages(), [GAMES])

    def test_switching_replaces_the_browser_and_never_leaves_two(self) -> None:
        for word, page in (("films", FILMS), ("face", self.home), ("games", GAMES), ("photos", self.home), ("off", self.home)):
            self.show(word)
            self.steps(5)
            self.assertEqual(self.pages()[-1], page)
        self.assertEqual(self.pages(), [FILMS, self.home, GAMES, self.home])
        running = [browser for browser in self.browsers if browser.returncode is None]
        self.assertEqual(len(running), 1)

    def test_browser_killed_four_times_in_a_row_is_back_within_five_seconds_each_time(self) -> None:
        self.steps(60)
        for _ in range(4):
            self.browsers[-1].returncode = -9
            count = len(self.opened)
            self.steps(4)
            self.assertEqual(len(self.opened), count + 1)
            self.assertIsNone(self.browsers[-1].returncode)

    def test_browser_that_keeps_dying_is_started_with_growing_pauses(self) -> None:
        for _ in range(240):
            self.session.step()
            if self.browsers and self.browsers[-1].returncode is None:
                self.browsers[-1].returncode = 1
            self.now += session.TICK
        self.assertGreaterEqual(len(self.opened), 8)
        self.assertLessEqual(len(self.opened), 14)

    def test_page_that_stopped_listening_gets_a_new_browser(self) -> None:
        self.steps(30)
        self.viewers = 0
        self.steps(session.LOST_SECONDS + 5)
        self.assertEqual(self.pages(), [self.home, self.home])
        self.assertEqual(self.browsers[0].signals[:1], ["terminate"])

    def test_film_page_is_never_restarted_for_not_listening(self) -> None:
        self.show("films")
        self.viewers = 0
        self.steps(session.LOST_SECONDS * 3)
        self.assertEqual(self.pages(), [FILMS])

    def test_close_stops_the_browser(self) -> None:
        self.steps(5)
        self.session.close()
        self.assertIsNotNone(self.browsers[-1].returncode)

    def test_missing_control_file_is_an_error_not_a_guess(self) -> None:
        (self.box.run_dir / control.FILE_NAME).unlink()
        with self.assertRaises(control.ControlError):
            self.session.step()
        self.assertEqual(self.opened, [])


class Reach(Stage):
    def rule(self, command: list[str]) -> str:
        rules = [word for word in command if word.startswith("--host-resolver-rules=")]
        self.assertEqual(len(rules), 1)
        return rules[0].partition("=")[2]

    def test_face_browser_finds_no_host_but_this_box(self) -> None:
        self.assertEqual(session.reachable(self.box, self.home), ["127.0.0.1"])
        rule = self.rule(session.command(self.box, self.home))
        self.assertEqual([part.strip() for part in rule.split(",")], ["MAP * ~NOTFOUND", "EXCLUDE 127.0.0.1"])

    def test_film_browser_finds_its_host_and_the_listed_ones(self) -> None:
        self.assertEqual(session.reachable(self.box, FILMS), ["films.example", "login.example", "*.cdn.example"])
        self.assertEqual(session.reachable(self.box, GAMES), ["games.example", "login.example", "*.cdn.example"])
        self.assertEqual(session.reachable(self.box, "http://[fd00::7]:8096/"), ["[fd00::7]", "login.example", "*.cdn.example"])

    def test_host_the_browser_may_find_is_told_from_one_it_may_not(self) -> None:
        for host, found in (("films.example", True), ("login.example", True), ("a.cdn.example", True), ("cdn.example", False), ("other.example", False), ("", False)):
            with self.subTest(host=host):
                self.assertEqual(session.finds(self.box, FILMS, host), found)
        self.assertTrue(session.finds(self.box, "http://[fd00::7]:8096/", "fd00::7"))
        self.assertFalse(session.finds(self.box, self.home, "films.example"))

    def test_browser_sends_no_packet_past_the_host_rule(self) -> None:
        self.assertIn("--webrtc-ip-handling-policy=disable_non_proxied_udp", session.command(self.box, GAMES))

    def test_command_ends_with_the_address_and_uses_the_profile(self) -> None:
        command = session.command(self.box, FILMS)
        self.assertEqual((command[0], command[-1]), (self.box.browser, FILMS))
        self.assertIn(f"--user-data-dir={self.box.profile_dir}", command)


class Question(unittest.TestCase):
    def setUp(self) -> None:
        self.web = bench.web(self, 200)
        self.other = bench.web(self, 200)
        self.box = bench.stage(self, {"SCREEN_FILMS_URL": self.web.url})

    def heard(self) -> bool | None:
        answer = session.asker(self.box)(self.web.url, 2)
        end = time.monotonic() + 5
        while answer() is None and time.monotonic() < end:
            time.sleep(0.01)
        return answer()

    def test_address_that_answers_may_be_opened(self) -> None:
        self.assertIs(self.heard(), True)
        self.web.forward(f"{self.other.url}web/")
        self.assertIs(self.heard(), True)

    def test_address_that_leads_to_a_dead_server_is_not_opened(self) -> None:
        self.web.forward(f"http://127.0.0.1:{bench.free_port()}/web/")
        self.assertIs(self.heard(), False)

    def test_address_that_leads_to_a_host_the_browser_may_not_find_is_not_opened(self) -> None:
        self.web.forward(f"http://localhost:{self.other.port}/web/")
        self.assertIs(self.heard(), False)
        self.assertEqual(self.other.server.hits, 0)


class RealProcess(unittest.TestCase):
    def setUp(self) -> None:
        self.box = bench.stage(self, {})
        self.started: list[subprocess.Popen] = []
        hands = session.Hands(spawn=self.spawn, ask=lambda url, seconds: lambda: True, viewers=lambda: 1, clock=time.monotonic, press=print)
        self.session = session.Session(self.box, hands)
        self.addCleanup(self.session.close)

    def spawn(self, command: list[str]) -> subprocess.Popen:
        self.started.append(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]))
        return self.started[-1]

    def test_killed_process_is_replaced_within_five_seconds(self) -> None:
        self.session.step()
        os.kill(self.started[0].pid, signal.SIGKILL)
        killed = time.monotonic()
        while len(self.started) < 2 and time.monotonic() - killed < 5:
            self.session.step()
            time.sleep(session.TICK)
        self.assertEqual(len(self.started), 2)
        self.assertLess(time.monotonic() - killed, 5)
        self.assertIsNone(self.started[1].poll())
        self.assertEqual(control.read(self.box.run_dir).show, "face")

    def test_close_ends_a_process_that_ignores_the_polite_signal(self) -> None:
        stubborn = subprocess.Popen([sys.executable, "-c", "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('up', flush=True); time.sleep(60)"], stdout=subprocess.PIPE)
        stubborn.stdout.readline()
        self.session.browser = stubborn
        self.session.close()
        stubborn.stdout.close()
        self.assertIsNotNone(stubborn.poll())


if __name__ == "__main__":
    unittest.main()
