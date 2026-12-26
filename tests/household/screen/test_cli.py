from __future__ import annotations

import contextlib
import io
import tempfile
import threading
import time
import unittest.mock
from dataclasses import replace
from pathlib import Path

from scripts.household.screen import cli, config, control
from scripts.household.screen.kiosk import session
from tests.household.screen import _bench as bench


class Command(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.web = bench.web(self, 200)
        self.box = bench.box(self.folder, {"SCREEN_FILMS_URL": self.web.url})
        self.environment = {config.VARIABLE: str(self.folder / "screen.env")}

    def call(self, *words: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(list(words), self.environment)
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue(), err.getvalue()

    def on(self) -> control.Control:
        return control.read(self.box.run_dir)

    def put(self, **changes: object) -> None:
        control.update(self.box.run_dir, lambda current: replace(current, **changes))

    def picture(self) -> None:
        (self.box.photos_dir / "one.png").write_bytes(b"picture")


class Show(Command):
    def test_no_argument_prints_what_is_on(self) -> None:
        self.assertEqual(self.call(), (0, "face\n", ""))
        self.put(show="off")
        self.assertEqual(self.call(), (0, "off\n", ""))

    def test_no_argument_tells_an_unplugged_projector_apart(self) -> None:
        bench.plug(self.folder, "disconnected")
        code, out, _ = self.call()
        self.assertEqual((code, out), (0, f"{cli.UNPLUGGED}\n"))

    def test_no_argument_names_the_native_program(self) -> None:
        self.put(run="menu.service")
        self.assertEqual(self.call()[1].split(), ["run", "menu.service"])

    def test_every_picture_can_be_switched_on(self) -> None:
        self.picture()
        for word in ("films", "photos", "off", "face"):
            with self.subTest(show=word):
                self.assertEqual(self.call("show", word)[0], 0)
                self.assertEqual(self.on().show, word)
                self.assertEqual(self.call()[1], f"{word}\n")

    def test_unknown_word_ends_with_an_error_that_names_the_choices(self) -> None:
        code, out, err = self.call("show", "cinema")
        self.assertNotEqual(code, 0)
        self.assertEqual(out, "")
        for choice in control.SHOWS:
            self.assertIn(choice, err)
        self.assertEqual(self.on().show, "face")

    def test_unknown_command_ends_with_an_error(self) -> None:
        code, _, err = self.call("dance")
        self.assertNotEqual(code, 0)
        for command in ("show", "say", "run"):
            self.assertIn(command, err)

    def test_show_without_a_picture_ends_with_an_error(self) -> None:
        self.assertNotEqual(self.call("show")[0], 0)

    def test_switching_counts_as_news_and_clears_card_and_program(self) -> None:
        self.put(card="old", card_until=time.time() + 60, run="menu.service")
        before = time.time()
        self.call("show", "off")
        now = self.on()
        self.assertEqual((now.show, now.run, now.card), ("off", "", ""))
        self.assertGreaterEqual(now.news, before)

    def test_address_that_does_not_answer_puts_a_card_on_the_face(self) -> None:
        self.put(show="photos")
        before = time.time()
        code, _, err = self.call("show", "games")
        now = self.on()
        self.assertEqual(code, 1)
        self.assertTrue(err)
        self.assertEqual(now.show, "face")
        self.assertRegex(now.card, "games.*not answer")
        self.assertEqual(now.alarm, "")
        self.assertGreater(now.card_until, before)

    def test_failed_switch_leaves_a_running_film_alone(self) -> None:
        self.put(show="films")
        self.assertEqual(self.call("show", "games")[0], 1)
        self.assertEqual((self.on().show, self.on().card), ("films", ""))

    def test_address_that_sends_the_browser_to_a_host_it_may_not_find_is_refused(self) -> None:
        other = bench.web(self, 200)
        self.web.forward(f"http://localhost:{other.port}/sign-in")
        code, _, err = self.call("show", "films")
        self.assertEqual(code, 1)
        self.assertIn("localhost", err)
        self.assertEqual(self.on().show, "face")
        self.assertEqual(other.server.hits, 0)

    def test_error_about_an_address_names_its_setting_and_never_the_address(self) -> None:
        dead = f"http://127.0.0.1:{bench.free_port()}/hidden-path-part/"
        bench.write(self.folder, {**bench.pairs(self.folder), "SCREEN_FILMS_URL": dead})
        code, _, err = self.call("show", "films")
        self.assertEqual(code, 1)
        self.assertIn("SCREEN_FILMS_URL", err)
        self.assertNotIn("hidden-path-part", err)
        self.assertEqual(self.on().show, "face")
        self.assertRegex(self.on().card, "films.*not answer")
        self.assertNotIn("hidden-path-part", self.on().card)

    def test_address_that_sends_the_browser_on_to_a_dead_server_puts_a_card_on_the_face(self) -> None:
        self.web.forward(f"http://127.0.0.1:{bench.free_port()}/web/")
        self.assertEqual(self.call("show", "films")[0], 1)
        self.assertEqual(self.on().show, "face")
        self.assertTrue(self.on().card)

    def test_address_that_sends_the_browser_on_within_its_own_host_is_shown(self) -> None:
        self.web.forward(f"{self.web.url}web/")
        self.assertEqual(self.call("show", "films")[0], 0)
        self.assertEqual(self.on().show, "films")

    def test_server_error_counts_as_no_answer(self) -> None:
        self.web.server.status = 503
        self.assertEqual(self.call("show", "films")[0], 1)
        self.assertEqual(self.on().show, "face")

    def test_sign_in_page_counts_as_an_answer(self) -> None:
        self.web.server.status = 401
        self.assertEqual(self.call("show", "films")[0], 0)
        self.assertEqual(self.on().show, "films")

    def test_photos_need_a_folder_with_pictures(self) -> None:
        self.assertEqual(self.call("show", "photos")[0], 1)
        self.assertEqual(self.on().show, "face")
        self.box.photos_dir.rmdir()
        self.assertEqual(self.call("show", "photos")[0], 1)
        self.assertEqual(self.on().show, "face")

    def test_photos_that_the_kiosk_user_cannot_read_are_refused(self) -> None:
        (self.box.photos_dir / "one.png").write_bytes(b"x")
        pages = bench.web(self, 200)
        pages.server.body = b'{"count": 0}'
        bench.write(self.folder, {**bench.pairs(self.folder), "SCREEN_PORT": str(pages.port)})
        self.assertEqual(self.call("show", "photos")[0], 1)
        self.assertEqual(self.on().show, "face")
        pages.server.body = b'{"count": 1}'
        self.assertEqual(self.call("show", "photos")[0], 0)
        self.assertEqual(self.on().show, "photos")

    def test_photos_asked_for_in_guest_mode_are_released_for_that_visit_only(self) -> None:
        self.picture()
        self.assertEqual(self.call("show", "photos")[0], 0)
        self.assertEqual(self.on().guests, "")
        bench.state(self.box, {"state": "guest", "since": "2026-01-01T10:00:00Z", "by": "ears"})
        self.assertEqual(self.call("show", "photos")[0], 0)
        self.assertEqual(self.on().guests, "2026-01-01T10:00:00Z")
        for word in ("face", "off", "films"):
            with self.subTest(word=word):
                self.put(guests="2026-01-01T10:00:00Z")
                self.assertEqual(self.call("show", word)[0], 0)
                self.assertEqual(self.on().guests, "")

    def test_photos_in_a_guest_visit_without_a_usable_start_are_refused(self) -> None:
        self.picture()
        for since in ("", None, "x" * (control.VISIT_LIMIT + 1), "a\nb"):
            with self.subTest(since=since):
                bench.state(self.box, {"state": "guest", "since": since, "by": "ears"})
                code, _, err = self.call("show", "photos")
                self.assertEqual((code, self.on().show), (1, "face"))
                self.assertTrue(err)

    def late(self, word: str, pause: float) -> list[int]:
        codes: list[int] = []
        other = threading.Timer(pause, lambda: codes.append(cli.main(["show", word], self.environment)))
        other.start()
        self.addCleanup(other.join)
        return codes

    def test_slow_switch_never_undoes_a_command_that_came_later(self) -> None:
        for status in (200, 503):
            with self.subTest(status=status):
                self.put(show="face", card="", card_until=0.0)
                self.web.server.status, self.web.server.pause = status, 0.6
                later = self.late("off", 0.2)
                code, _, err = self.call("show", "films")
                self.assertEqual((code, later), (1, [0]))
                self.assertTrue(err)
                self.assertEqual((self.on().show, self.on().card), ("off", ""))

    def test_later_of_two_slow_switches_wins(self) -> None:
        games = bench.web(self, 200)
        bench.write(self.folder, {**bench.pairs(self.folder), "SCREEN_FILMS_URL": self.web.url, "SCREEN_GAMES_URL": games.url})
        self.web.server.pause = games.server.pause = 0.6
        codes: list[int] = []
        later = threading.Timer(0.2, lambda: codes.append(cli.main(["show", "games"], self.environment)))
        later.start()
        first = self.call("show", "films")[0]
        later.join()
        self.assertEqual((first, codes, self.on().show), (0, [0], "games"))

    def test_slow_switch_holds_when_the_kiosk_wrote_meanwhile(self) -> None:
        self.put(show="games")
        self.web.server.pause = 0.6

        def kiosk() -> None:
            now = time.time()
            control.update(self.box.run_dir, lambda current: control.fallen(current, "The games do not answer.", now, now + 12))

        other = threading.Timer(0.2, kiosk)
        other.start()
        code = self.call("show", "films")[0]
        other.join()
        self.assertEqual((code, self.on().show, self.on().card), (0, "films", ""))

    def test_clock_that_was_set_back_refuses_no_switch(self) -> None:
        self.put(asked=time.time() + 3600)
        self.assertEqual(self.call("show", "films")[0], 0)
        self.assertLessEqual(self.on().asked, time.time())

    def test_switch_without_a_projector_is_kept_and_noted(self) -> None:
        bench.plug(self.folder, "disconnected")
        code, _, err = self.call("show", "off")
        self.assertEqual(code, 0)
        self.assertTrue(err)
        self.assertEqual(self.on().show, "off")


class Say(Command):
    def test_card_lies_over_the_face_for_the_card_time(self) -> None:
        before = time.time()
        self.assertEqual(self.call("say", "Dinner is ready")[0], 0)
        now = self.on()
        self.assertEqual((now.show, now.card, now.alarm), ("face", "Dinner is ready", ""))
        self.assertAlmostEqual(now.card_until, before + self.box.card_seconds, delta=5)
        self.assertGreaterEqual(now.news, before)

    def test_card_lies_over_the_photos(self) -> None:
        self.put(show="photos")
        self.assertEqual(self.call("say", "Hello")[0], 0)
        self.assertEqual((self.on().show, self.on().card), ("photos", "Hello"))

    def test_card_never_covers_a_film_a_game_or_a_native_program(self) -> None:
        for covered in ({"show": "films"}, {"show": "games"}, {"run": "menu.service"}):
            with self.subTest(on=covered):
                self.put(show="face", run="", card="")
                self.put(**covered)
                before = self.on()
                self.assertEqual(self.call("say", "Dinner is ready")[0], 1)
                self.assertEqual(self.on(), before)

    def test_alarm_takes_the_screen_from_a_film(self) -> None:
        for alarm in control.ALARMS:
            with self.subTest(alarm=alarm):
                self.put(show="films")
                self.assertEqual(self.call("say", "--alarm", alarm, "Leave the house")[0], 0)
                now = self.on()
                self.assertEqual((now.show, now.run, now.card, now.alarm), ("face", "", "Leave the house", alarm))
                self.assertAlmostEqual(now.card_until, time.time() + self.box.alarm_seconds, delta=5)

    def test_alarm_takes_the_screen_from_a_native_program_and_from_off(self) -> None:
        for covered, base in (({"run": "menu.service"}, "face"), ({"run": "", "show": "off"}, "off")):
            with self.subTest(on=covered):
                self.put(**covered)
                self.assertEqual(self.call("say", "--alarm", "water", "Water in the cellar")[0], 0)
                now = self.on()
                self.assertEqual((now.show, now.run, now.alarm), (base, "", "water"))

    def test_plain_card_never_replaces_a_live_alarm_but_a_new_alarm_does(self) -> None:
        self.assertEqual(self.call("say", "--alarm", "smoke", "Leave the flat")[0], 0)
        before = self.on()
        self.assertEqual(self.call("say", "Dinner is ready")[0], 1)
        self.assertEqual(self.on(), before)
        self.assertEqual(self.call("say", "--alarm", "fire", "Leave the house")[0], 0)
        self.assertEqual((self.on().card, self.on().alarm), ("Leave the house", "fire"))

    def test_live_alarm_gives_way_to_the_all_clear_only(self) -> None:
        (self.box.photos_dir / "one.png").write_bytes(b"x")
        self.call("say", "--alarm", "smoke", "Smoke in the kitchen")
        for words in (("show", "films"), ("show", "games"), ("show", "photos"), ("show", "off"), ("run", "menu.service")):
            with self.subTest(words=words):
                self.assertEqual(self.call(*words)[0], 1)
                self.assertEqual((self.on().show, self.on().run, self.on().card, self.on().alarm), ("face", "", "Smoke in the kitchen", "smoke"))
        self.assertEqual(self.call("show", "face")[0], 0)
        self.assertEqual((self.on().card, self.on().alarm), ("", ""))
        self.assertEqual(self.call("show", "off")[0], 0)

    def test_alarm_whose_time_is_over_holds_nothing_back(self) -> None:
        self.put(card="Smoke", alarm="smoke", card_until=time.time() - 1)
        self.assertEqual(self.call("show", "films")[0], 0)
        self.assertEqual(self.on().show, "films")

    def test_plain_card_shows_again_once_the_alarm_time_is_over(self) -> None:
        self.put(card="Leave the flat", alarm="smoke", card_until=time.time() - 1)
        self.assertEqual(self.call("say", "Dinner is ready")[0], 0)
        self.assertEqual((self.on().card, self.on().alarm), ("Dinner is ready", ""))

    def test_unknown_alarm_ends_with_an_error_that_names_the_choices(self) -> None:
        code, _, err = self.call("say", "--alarm", "rain", "Wet")
        self.assertNotEqual(code, 0)
        for alarm in control.ALARMS:
            self.assertIn(alarm, err)

    def test_plain_card_is_refused_while_the_screen_is_off(self) -> None:
        self.put(show="off")
        self.assertEqual(self.call("say", "Hello")[0], 1)
        self.assertEqual((self.on().show, self.on().card), ("off", ""))

    def test_empty_long_or_unprintable_text_is_refused(self) -> None:
        for text in ("", "   ", "x" * (control.CARD_LIMIT + 1), "bell\x07"):
            with self.subTest(text=text[:8]):
                self.assertEqual(self.call("say", text)[0], 1)
                self.assertEqual(self.on().card, "")

    def test_words_nobody_else_may_read_come_on_standard_input(self) -> None:
        with unittest.mock.patch("sys.stdin", io.StringIO("1. Fox 2 wins\n")):
            self.assertEqual(self.call("say", "-")[0], 0)
        self.assertEqual(self.on().card, "1. Fox 2 wins")
        with unittest.mock.patch("sys.stdin", io.StringIO("")):
            self.assertEqual(self.call("say", "-")[0], 1)

    def test_line_breaks_become_spaces(self) -> None:
        self.call("say", "one\n two\tthree")
        self.assertEqual(self.on().card, "one two three")


class Run(Command):
    def test_allowed_unit_takes_the_screen(self) -> None:
        self.put(show="photos")
        self.assertEqual(self.call("run", "menu.service")[0], 0)
        self.assertEqual((self.on().show, self.on().run), ("face", "menu.service"))

    def test_program_is_refused_while_no_projector_is_plugged_in(self) -> None:
        bench.plug(self.folder, "disconnected")
        code, _, err = self.call("run", "menu.service")
        self.assertEqual(code, 1)
        self.assertTrue(err)
        self.assertEqual(self.on().run, "")

    def test_unit_name_with_a_systemd_escape_is_written_so_that_it_can_be_read(self) -> None:
        unit = "my\\x2dmenu.service"
        bench.write(self.folder, {**bench.pairs(self.folder), "SCREEN_RUN_UNITS": unit})
        self.assertEqual(self.call("run", unit)[0], 0)
        self.assertEqual(self.on().run, unit)

    def test_other_unit_is_refused(self) -> None:
        for unit in ("ssh.service", "menu.service.evil", "", "../menu.service"):
            with self.subTest(unit=unit):
                self.assertEqual(self.call("run", unit)[0], 1)
                self.assertEqual(self.on().run, "")


class Press(Command):
    def test_keys_are_kept_for_the_film_page_and_the_games_page(self) -> None:
        for word in control.REMOTE:
            with self.subTest(word=word):
                self.put(show=word, keys="", keys_at=0.0)
                before = time.time()
                self.assertEqual(self.call("press", "tab", "tab", "enter")[0], 0)
                self.assertEqual(self.on().keys, "tab tab enter")
                self.assertGreaterEqual(self.on().keys_at, before)
                self.assertEqual(self.on().show, word)

    def test_same_keys_asked_for_again_count_as_a_new_request(self) -> None:
        self.put(show="films")
        self.call("press", "enter")
        first = self.on().keys_at
        self.put(keys="")
        time.sleep(0.01)
        self.call("press", "enter")
        self.assertGreater(self.on().keys_at, first)

    def test_keys_wait_until_the_kiosk_took_the_keys_sent_before(self) -> None:
        self.put(show="films")
        self.assertEqual(self.call("press", "tab", "tab")[0], 0)
        kiosk = threading.Timer(0.4, lambda: self.put(keys=""))
        kiosk.start()
        started = time.time()
        code = self.call("press", "enter")[0]
        kiosk.join()
        self.assertEqual((code, self.on().keys), (0, "enter"))
        self.assertGreaterEqual(time.time() - started, 0.3)

    def test_keys_that_no_kiosk_took_give_way_once_they_are_too_old(self) -> None:
        self.put(show="films", keys="tab", keys_at=time.time() - session.KEY_SECONDS + 0.4)
        self.assertEqual(self.call("press", "enter")[0], 0)
        self.assertEqual(self.on().keys, "enter")

    def test_keys_go_nowhere_but_to_a_web_page(self) -> None:
        for changes in ({"show": "face"}, {"show": "photos"}, {"show": "off"}, {"show": "films", "run": "menu.service"}):
            with self.subTest(changes=changes):
                self.put(**{"keys": "", "keys_at": 0.0, "run": "", **changes})
                code, _, err = self.call("press", "enter")
                self.assertEqual((code, self.on().keys, self.on().keys_at), (1, "", 0.0))
                self.assertTrue(err)

    def test_word_that_names_no_key_is_refused_with_the_choices(self) -> None:
        self.put(show="films")
        for words in (["hunter2"], ["tab", "Return"], ["enter", "a"], []):
            with self.subTest(words=words):
                code, _, err = self.call("press", *words)
                self.assertNotEqual(code, 0)
                self.assertEqual(self.on().keys, "")
                self.assertTrue(all(key in err for key in control.KEYS))

    def test_more_keys_than_one_command_may_take_are_refused(self) -> None:
        self.put(show="films")
        self.assertEqual(self.call("press", *["tab"] * control.KEY_LIMIT)[0], 0)
        self.put(keys="", keys_at=0.0)
        code, _, err = self.call("press", *["tab"] * (control.KEY_LIMIT + 1))
        self.assertEqual((code, self.on().keys), (1, ""))
        self.assertTrue(err)

    def test_keys_wait_while_an_alarm_is_on_or_no_projector_is_plugged_in(self) -> None:
        self.put(show="films")
        bench.plug(self.folder, "disconnected")
        self.assertEqual(self.call("press", "enter")[0], 1)
        bench.plug(self.folder, "connected")
        self.assertEqual(self.call("say", "--alarm", "fire", "Fire.")[0], 0)
        self.assertEqual(self.call("press", "enter")[0], 1)
        self.assertEqual(self.on().keys, "")


class Trouble(Command):
    def test_missing_variable_ends_with_an_error(self) -> None:
        self.environment = {}
        code, out, err = self.call()
        self.assertEqual((code, out), (1, ""))
        self.assertIn(config.VARIABLE, err)

    def test_missing_settings_file_ends_with_an_error_that_names_it(self) -> None:
        missing = self.folder / "nowhere.env"
        self.environment = {config.VARIABLE: str(missing)}
        code, _, err = self.call("show", "face")
        self.assertEqual(code, 1)
        self.assertIn(str(missing), err)

    def test_missing_run_folder_ends_every_command_with_an_error_that_names_it(self) -> None:
        (self.box.run_dir / control.FILE_NAME).unlink()
        self.box.run_dir.rmdir()
        for words in (("show", "face"), ("show", "off"), ("say", "hello"), ("say", "--alarm", "fire", "Leave"), ("run", "menu.service"), ()):
            with self.subTest(words=words):
                code, _, err = self.call(*words)
                self.assertEqual(code, 1)
                self.assertIn(str(self.box.run_dir), err)

    def test_missing_control_file_ends_with_an_error_that_names_it(self) -> None:
        target = self.box.run_dir / control.FILE_NAME
        target.unlink()
        for words in ((), ("show", "off"), ("say", "Hello"), ("run", "menu.service")):
            with self.subTest(words=words):
                code, _, err = self.call(*words)
                self.assertEqual(code, 1)
                self.assertIn(str(target), err)
                self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
