import errno
import os
import subprocess
import sys
import threading
import time
from functools import partial
from pathlib import Path
from unittest import main, mock

from scripts.household.voice import state
from scripts.household.voice.turn import Turn
from tests.household.voice._room import QUESTION, SPEECH, Room

CRASH = """
import os, sys
from pathlib import Path
from scripts.household.voice import state
run = Path(sys.argv[1])
real = state.LIBC
class Crashing:
    def renameat2(self, *names):
        os.rename(run / "coming", run / "state.json")
        real.renameat2(*names)
        os._exit(9)
state.LIBC = Crashing()
board = state.Board(run, state.now)
if sys.argv[2] == "mend":
    board.mend()
else:
    board.put("listening", *(() if len(sys.argv) > 3 else (False,)))
"""


def no_room(*paths):
    real = os.open

    def opened(name, *rest, **more):
        if os.fspath(name) in map(str, paths) and rest and rest[0] & os.O_CREAT:
            raise OSError(errno.ENOSPC, "No space left on device", str(name))
        return real(name, *rest, **more)

    return mock.patch("os.open", opened)


class Shelf(Room):
    def setUp(self):
        super().setUp()
        self.board = state.Board(self.path / "run", state.now)
        self.mute = state.Mute(self.board, self.path / "keep")
        self.file, self.kept = self.path / "run/mute", self.path / "keep/mute"

    def service_mutes(self):
        (self.path / "run/new").write_text("walle-guest")
        (self.path / "run/new").rename(self.file)

    def crash(self, how):
        text = self.guest()
        (self.path / "run/state.json").rename(self.path / "run/coming")
        (self.path / "run/state.json").write_text("{" if how == "mend" else '{"state": "idle", "since": "", "by": "voice"}')
        ended = subprocess.run([sys.executable, "-c", CRASH, str(self.path / "run"), how], timeout=20, check=False)
        self.assertEqual(ended.returncode, 9)
        return text


class Guests(Shelf):
    def test_a_crash_in_the_middle_of_a_write_loses_no_guest(self):
        for how in ("put", "mend"):
            with self.subTest(how):
                text = self.crash(how)
                self.start()
                time.sleep(0.3)
                self.assertEqual((self.path / "run/state.json").read_text(), text)
                self.assertFalse((self.path / "opened").exists())
                self.finish()
                self.assertEqual([file.name for file in (self.path / "run").iterdir()], ["state.json"])

    def test_the_end_of_the_service_brings_a_lost_guest_back(self):
        text = self.crash("put")
        self.assertFalse(state.Board(self.path / "run", state.now).put("muted", again=False))
        self.assertEqual((self.path / "run/state.json").read_text(), text)

    def test_a_newer_state_of_another_service_wins_over_a_lost_one(self):
        self.crash("put")
        text = self.sign("hot")
        self.board.recover()
        self.assertEqual((self.path / "run/state.json").read_text(), text)
        self.assertEqual([file.name for file in (self.path / "run").iterdir()], ["state.json"])

    def test_heat_that_comes_in_the_middle_of_a_write_stays_only_while_he_is_idle(self):
        move = state._move

        def late(heat, *names):
            next(heat, str)()
            move(*names)

        for word, stays in (("idle", "hot"), ("listening", "listening")):
            with self.subTest(word):
                self.sign("idle")
                heat = iter([lambda: self.sign("hot")])
                with mock.patch("scripts.household.voice.state._move", partial(late, heat)):
                    self.board.put(word, again=True)
                self.assertEqual(self.shown(), stays)
                self.assertEqual([file.name for file in (self.path / "run").iterdir()], ["state.json"])

    def test_the_same_word_of_another_service_is_replaced_once(self):
        self.sign("idle")
        self.assertTrue(self.board.put("idle", again=False))
        self.assertEqual(self.board.read(), state.Sign("idle", "voice"))
        self.assertFalse(self.board.put("idle", again=False))

    def test_unmute_makes_a_state_file_readable_for_the_service(self):
        for name in ("idle", "guest"):
            with self.subTest(name):
                text = self.sign(name)
                (self.path / "run/state.json").chmod(0o600)
                self.board.mend()
                self.assertEqual((self.path / "run/state.json").stat().st_mode & 0o777, 0o644)
                self.assertEqual((self.path / "run/state.json").read_text(), text)


class LateMute(Shelf):
    def waits_at(self, service):
        self.services.held = service
        self.services.hold.clear()
        self.services.seen.clear()

    def goes_on(self, turn):
        self.services.hold.set()
        turn.join(5)
        self.assertFalse(turn.is_alive())

    def deafens(self):
        yield "file", self.file.touch
        yield "button", self.mute.toggle
        yield "guest", self.guest

    def asks_and_mutes(self, service, how):
        for path in (self.file, self.kept, self.path / "run/state.json"):
            path.unlink(missing_ok=True)
        self.waits_at(service)
        turn = Turn(SPEECH * 1600, self.tools)
        turn.start()
        self.until(lambda: self.services.asked(service))
        how()
        self.goes_on(turn)

    def test_no_question_goes_out_after_a_mute(self):
        self.start()
        self.finish()
        for service, later in (
            ("/v1/model/info", "/v1/audio/transcriptions"),
            ("/v1/audio/transcriptions", "/v1/responses"),
            ("/v1/toolsets", "/v1/responses"),
        ):
            for name, how in self.deafens():
                with self.subTest(service, how=name):
                    self.asks_and_mutes(service, how)
                    self.assertEqual(self.services.asked(later), [])

    def test_no_answer_begins_after_a_mute(self):
        self.settings["quiet"]["mode"] = "text"
        self.start()
        self.finish()
        for service, hour in (("/v1/responses", 12), ("/v1/responses", 23), ("/v1/audio/speech", 12)):
            self.hour = hour
            for name, how in self.deafens():
                with self.subTest(service, hour=hour, how=name):
                    self.asks_and_mutes(service, how)
                    self.assertEqual((self.played(), self.cards()), (0, []))

    def test_a_mute_that_is_over_again_still_drops_the_question(self):
        self.waits_at("/v1/responses")
        self.start()
        self.say(QUESTION)
        self.until(lambda: self.services.asked("/v1/responses"))
        turn = self.listener.turn
        self.file.touch()
        self.until(lambda: self.device() == "closed")
        self.file.unlink()
        self.until(lambda: self.device() != "closed" and self.shown() == "idle")
        self.goes_on(turn)
        self.assertEqual((self.played(), self.cards()), (0, []))


class TwoMutes(Shelf):
    def test_a_mute_of_a_person_outlives_a_service_that_comes_and_goes_at_once(self):
        self.mute.close()
        self.mute.follow()
        self.service_mutes()
        self.file.unlink()
        self.mute.follow()
        self.assertTrue(self.mute.on())
        self.assertEqual(self.file.read_text(), "")

    def test_a_mute_of_a_person_outlives_a_service_that_comes_or_goes_while_he_looks(self):
        for comes, before in ((False, False), (True, True), (True, False)):
            with self.subTest(comes=comes, before=before):
                self.mute.close()
                if not comes:
                    self.service_mutes()
                self.mute.follow()
                self.mute.follow()
                with self.goes_at_the_look(comes, before):
                    self.mute.follow()
                self.mute.follow()
                self.assertTrue(self.mute.on())
                self.assertEqual(self.file.read_text(), "")

    def goes_at_the_look(self, comes, before):
        real, looked = Path.lstat, []

        def look(path):
            first = path == self.file and not looked
            if first:
                looked.append(path)
                if comes:
                    self.service_mutes()
                if before:
                    path.unlink()
            found = real(path)
            if first:
                path.unlink()
            return found

        return mock.patch.object(Path, "lstat", look)

    def test_a_person_who_unmutes_while_he_looks_stays_heard(self):
        self.mute.close()
        self.mute.follow()
        self.file.unlink()
        looked = []

        def came():
            looked.append(True)
            return len(looked) == 2 and state.Mute(self.board, self.kept.parent).open()

        with mock.patch.object(self.mute, "_came", came):
            self.mute.follow()
        self.assertEqual((len(looked), self.mute.on()), (2, False))

    def test_unmute_never_takes_a_mute_that_comes_at_that_moment(self):
        for name in ("os.rename", "pathlib.Path.unlink"):
            with self.subTest(name):
                self.mute.close()
                self.assertTrue(self.comes_at(name, self.mute.open) in (False, None) or self.file.exists())
                self.assertEqual(self.file.read_text(), "walle-guest")
                self.assertTrue(self.mute.on())
                self.file.unlink()

    def comes_at(self, name, act):
        module, _, call = name.rpartition(".")
        real = os.rename if module == "os" else Path.unlink
        came = []

        def first(*names, **more):
            if not came and str(names[0]) == str(self.file):
                came.append(True)
                (self.path / "run/new").write_text("walle-guest")
                real_rename(self.path / "run/new", self.file)
            return real(*names, **more)

        real_rename = os.rename
        with mock.patch(name, first) if module == "os" else mock.patch.object(Path, call, first):
            answer = act()
        if not came:
            self.service_mutes()
        return answer

    def test_a_mute_a_person_asks_for_outlives_the_one_of_a_service(self):
        self.service_mutes()
        self.start()
        self.assertTrue(self.mute.close())
        time.sleep(0.2)
        self.assertEqual(self.file.read_text(), "walle-guest")
        self.file.unlink()
        self.until(self.file.exists)
        time.sleep(0.3)
        self.assertFalse((self.path / "opened").exists())
        self.assertTrue(self.mute.open())
        self.until(lambda: self.device() != "closed")

    def test_a_service_may_write_its_name_a_moment_later(self):
        self.start()
        self.until(lambda: self.device() != "closed")
        self.file.touch()
        time.sleep(0.4)
        self.file.write_text("walle-guest")
        time.sleep(1.2)
        self.assertFalse(self.kept.exists())
        self.file.unlink()
        self.until(lambda: self.device() != "closed")

    def test_unmute_waits_for_the_name_of_a_service(self):
        with self.file.open("w") as file:
            opened = []
            unmute = threading.Thread(target=lambda: opened.append(self.mute.open()))
            unmute.start()
            time.sleep(0.3)
            self.assertTrue(self.mute.on())
            file.write("walle-guest")
        unmute.join()
        self.assertEqual((opened, self.file.read_text()), ([False], "walle-guest"))

    def test_a_mute_of_a_person_that_only_he_may_read_is_his(self):
        self.file.touch()
        real = state._read

        def read(path):
            if path in (self.file, self.mute.leaving):
                raise PermissionError(errno.EACCES, "Permission denied", str(path))
            return real(path)

        with mock.patch("scripts.household.voice.state._read", read):
            self.assertTrue(self.mute.open())
            self.file.write_text("walle-guest")
            self.assertFalse(self.mute.open())

    def test_unmute_leaves_him_deaf_when_a_crash_left_it_half_done(self):
        self.file.write_text("walle-guest")
        self.file.rename(self.path / "run/.mute.leaving")
        self.assertTrue(self.mute.on())
        self.assertFalse(self.mute.open())
        self.assertEqual(self.file.read_text(), "walle-guest")


class NoRoom(Shelf):
    def test_he_is_deaf_although_the_shared_file_cannot_be_made(self):
        self.start()
        self.until(lambda: self.device() != "closed" and self.shown() == "idle")
        with no_room(self.file):
            self.say("mute*3")
            self.until(lambda: self.device() == "closed" and self.kept.exists())
            opened = (self.path / "opened").read_text()
            time.sleep(0.5)
            self.assertEqual(((self.path / "opened").read_text(), self.shown()), (opened, "muted"))
            self.assertTrue(self.logs)
        self.until(self.file.exists)

    def test_he_is_deaf_although_neither_file_can_be_made(self):
        self.start()
        self.until(lambda: self.device() != "closed" and self.shown() == "idle")
        with no_room(self.file, self.kept):
            self.say("mute*3")
            self.until(lambda: self.device() == "closed")
            time.sleep(0.5)
            self.assertEqual((self.device(), self.shown()), ("closed", "muted"))
        self.until(lambda: self.file.exists() and self.kept.exists())

    def test_a_mute_without_a_copy_outlives_the_one_of_a_service(self):
        self.service_mutes()
        with no_room(self.kept):
            self.assertFalse(self.mute.close())
            self.file.unlink()
            self.mute.follow()
            self.assertEqual(self.file.read_text(), "")

    def test_another_program_unmutes_him_although_the_shared_file_cannot_be_made(self):
        self.start()
        self.until(lambda: self.device() != "closed")
        with no_room(self.file):
            self.say("mute*3")
            self.until(lambda: self.device() == "closed" and self.kept.exists())
            self.assertTrue(state.Mute(self.board, self.path / "keep").open())
            self.until(lambda: self.device() != "closed")
            self.assertFalse(self.kept.exists())

    def test_an_unmute_while_the_copy_is_written_is_not_forgotten(self):
        with no_room(self.file), mock.patch("scripts.household.voice.state._settle", lambda path: path.unlink() or path.lstat()):
            self.mute.close()
            self.assertTrue(self.mute.on())
            self.mute.follow()
            self.assertFalse(self.mute.on())

    def test_he_stays_deaf_after_a_restart_without_the_shared_file(self):
        self.kept.touch()
        with no_room(self.file):
            self.start()
            time.sleep(0.4)
            self.assertFalse((self.path / "opened").exists())
            self.assertTrue(self.kept.exists())

    def test_the_button_works_although_the_shared_file_cannot_be_made(self):
        self.settings["panel"] = {"chip": "gpiochip0", "button": 17, "light": -1}
        self.start()
        self.until(lambda: self.device() != "closed")
        with no_room(self.file):
            (self.path / "press").touch()
            self.until(lambda: self.device() == "closed" and self.kept.exists())
        self.until(self.file.exists)
        (self.path / "press").touch()
        self.until(lambda: self.device() != "closed")


if __name__ == "__main__":
    main()
