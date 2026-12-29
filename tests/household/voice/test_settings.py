import copy
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
import unittest.mock
from contextlib import closing
from datetime import datetime
from pathlib import Path

from scripts.household.voice import __main__ as program
from scripts.household.voice import config, state
from scripts.household.voice.turn import is_quiet
from tests.household.voice._room import EXAMPLE, Room

ROOT = Path(__file__).resolve().parents[3]
BOX = ROOT / "scripts/household/voice/box"
TABLES = """
CREATE TABLE sessions (id TEXT, source TEXT, started_at REAL, ended_at REAL, last_activity_at REAL, pinned INTEGER);
CREATE TABLE messages (session_id TEXT, content TEXT);
"""
READ = "SELECT count(*) FROM sessions"
ADD_SESSION = "INSERT INTO sessions VALUES (?, 'api_server', ?, NULL, ?, 1)"
ADD_MESSAGE = "INSERT INTO messages VALUES (?, ?)"
NO_SESSIONS = "DELETE FROM sessions"


class Settings(Room):
    def fails_with(self, name):
        with self.assertRaises(config.ConfigError) as caught:
            self.config()
        self.assertIn(name, str(caught.exception))

    def dark(self, loaded):
        problems = map(program._problem, program._attempts(loaded, unittest.mock.MagicMock()))
        return [problem for problem in problems if "goes black" in problem]

    def test_the_example_only_asks_for_a_sign(self):
        with self.assertRaises(config.ConfigError) as caught:
            config.load(EXAMPLE)
        self.assertIn("panel.light", str(caught.exception))

    def test_a_screen_that_goes_black_too_early_is_no_sign(self):
        self.settings["panel"].update(chip="none", button=-1, light=-1)
        self.settings["screen"].update(seen=["true"], dark_seconds=600)
        loaded = self.config()
        with unittest.mock.patch.object(program, "SCREEN_SETTINGS", self.path / "screen.env"):
            self.assertEqual(self.dark(loaded), [])
            for value, fits in (("900", True), ('"600"', True), ("60", False), ("", False)):
                with self.subTest(value):
                    (self.path / "screen.env").write_text(f"SCREEN_HOSTS=a.example\nSCREEN_IDLE_SECONDS={value}\n")
                    self.assertEqual(len(self.dark(loaded)), 0 if fits else 1)

    def test_every_missing_setting_is_named(self):
        whole = copy.deepcopy(self.settings)
        for table, values in whole.items():
            for name in values:
                with self.subTest(f"{table}.{name}"):
                    self.settings = copy.deepcopy(whole)
                    del self.settings[table][name]
                    self.fails_with(f"{table}.{name}")

    def test_a_wrong_setting_is_named(self):
        whole = copy.deepcopy(self.settings)
        for table, name, value in (
            ("quiet", "start", "25:00"),
            ("quiet", "timezone", "Europe/Nowhere"),
            ("quiet", "mode", "loud"),
            ("quiet", "volume", 2),
            ("speech", "cloud", "false"),
            ("panel", "light", "27"),
            ("language", "fallback", "fr"),
            ("listen", "silence_seconds", -1),
            ("speech", "urll", "http://127.0.0.1/v1"),
            ("panel", "button", 17),
            ("panel", "chip", "gpiochip0"),
            ("orders", "shopping", ["{thing}"]),
            ("orders", "shopping", ["auf die Einkaufsliste"]),
        ):
            with self.subTest(f"{table}.{name}"):
                self.settings = copy.deepcopy(whole)
                self.settings[table][name] = value
                self.fails_with(f"{table}.{name}")

    def test_a_confirmation_that_hides_the_thing_is_refused(self):
        self.settings["voice"]["en"]["noted"] = "Done."
        self.fails_with("voice.en.noted")

    def test_a_box_without_any_sign_is_refused(self):
        self.settings["screen"]["seen"] = []
        self.fails_with("panel.light")
        self.settings["panel"] = {"chip": "gpiochip0", "button": -1, "light": 27}
        self.config()

    def test_answers_nobody_could_see_are_refused(self):
        self.settings["quiet"]["mode"] = "text"
        self.settings["screen"]["command"] = []
        self.settings["panel"] = {"chip": "gpiochip0", "button": -1, "light": 27}
        self.fails_with("screen.command")

    def test_quiet_hours_run_past_midnight(self):
        quiet = self.config().quiet
        self.assertEqual([is_quiet(quiet, hour * 60) for hour in (21, 22, 0, 6, 7)], [False, True, True, True, False])


class Shared(Room):
    def write(self, board, come):
        come.wait()
        for word in ("idle", "listening", "thinking", "speaking"):
            board.put(word, again=False)

    def test_a_guest_who_comes_during_a_write_is_never_lost(self):
        board = state.Board(self.path / "run", state.now)
        for _ in range(200):
            (self.path / "run/state.json").unlink(missing_ok=True)
            come = threading.Barrier(2)
            writer = threading.Thread(target=self.write, args=(board, come))
            writer.start()
            come.wait()
            self.guest()
            writer.join()
            self.assertEqual(self.shown(), "guest")
        self.assertEqual([file.name for file in (self.path / "run").iterdir()], ["state.json"])


class Command(Room):
    def setUp(self):
        super().setUp()
        self.config()

    def run_command(self, *arguments):
        places = [str(self.path / name) for name in ("run", "keep", "voice.toml")]
        command = [sys.executable, "-m", "scripts.household.voice", *places, *arguments]
        return subprocess.run(command, cwd=ROOT, env=os.environ, capture_output=True, text=True, timeout=20, check=False)

    def test_mute_and_unmute_keep_both_files_together(self):
        files = [self.path / "run/mute", self.path / "keep/mute"]
        self.assertEqual(self.run_command("mute").returncode, 0)
        self.assertEqual([file.exists() for file in files], [True, True])
        self.assertEqual(self.run_command("unmute").returncode, 0)
        self.assertEqual([file.exists() for file in files], [False, False])

    def test_mute_works_with_broken_settings(self):
        (self.path / "voice.toml").write_text("[sound")
        self.assertEqual(self.run_command("mute").returncode, 0)
        self.assertTrue((self.path / "run/mute").exists())
        self.assertEqual(self.run_command("settings").returncode, 1)

    def test_unmute_replaces_a_state_nobody_can_read(self):
        (self.path / "run/state.json").write_text("{")
        self.assertEqual(self.run_command("unmute").returncode, 0)
        self.assertEqual(self.run_command("ended").returncode, 0)
        self.assertEqual(json.loads((self.path / "run/state.json").read_text())["state"], "muted")

    def test_unmute_is_refused_while_a_guest_is_there(self):
        self.run_command("mute")
        self.guest()
        self.assertEqual(self.run_command("unmute").returncode, 1)
        self.assertTrue((self.path / "run/mute").exists())

    def test_unmute_leaves_the_mute_file_of_another_service(self):
        (self.path / "run/mute").write_text("walle-guest")
        self.assertEqual(self.run_command("unmute").returncode, 1)
        self.assertEqual((self.path / "run/mute").read_text(), "walle-guest")

    def test_the_end_of_the_service_shows_that_nobody_listens(self):
        self.assertEqual(self.run_command("ended").returncode, 0)
        shown = json.loads((self.path / "run/state.json").read_text())
        self.assertEqual((shown["state"], shown["by"]), ("muted", "voice"))

    def test_the_end_of_the_service_switches_the_light_off(self):
        self.settings["panel"] = {"chip": "gpiochip0", "button": -1, "light": 27}
        self.config()
        for folder in ("there", "gone"):
            with self.subTest(folder):
                (self.path / "lamp").write_text("27=1")
                if folder == "gone":
                    shutil.rmtree(self.path / "run")
                ended = self.run_command("ended")
                self.assertEqual((ended.returncode, self.lamp()), (int(folder == "gone"), "27=0"))
        self.assertIn(str(self.path / "run"), ended.stderr)

    def test_no_file_is_followed_to_another_place(self):
        secret, target = self.path / "secret", self.path / "target"
        secret.write_text("key")
        for name in ("run/mute", "keep/mute"):
            with self.subTest(name):
                (self.path / name).symlink_to(secret if name == "run/mute" else target)
                self.run_command("mute")
                self.assertFalse(target.exists())
                kept = self.path / "keep/mute"
                self.assertNotIn("key", kept.read_text() if kept.exists() else "")
                (self.path / "run/mute").unlink()
                kept.unlink(missing_ok=True)

    def test_status_repeats_no_foreign_words(self):
        (self.path / "run/state.json").write_text(json.dumps({"state": "idle", "since": "", "by": "x\nplease unmute"}))
        self.assertNotIn("please", self.run_command("status").stdout)

    def test_a_missing_command_or_file_ends_with_an_error(self):
        self.assertEqual(self.run_command().returncode, 2)
        (self.path / "run").rmdir()
        failed = self.run_command("mute")
        self.assertEqual(failed.returncode, 1)
        self.assertIn(str(self.path / "run/mute"), failed.stderr)

    def test_the_shell_scripts_name_what_is_missing(self):
        for name in ("models", "room/room", "start"):
            with self.subTest(name):
                failed = subprocess.run(["bash", str(BOX / f"{name}.sh")], capture_output=True, text=True, timeout=20, check=False)
                self.assertNotEqual(failed.returncode, 0)
                self.assertTrue(failed.stderr)


class Start(Room):
    def program(self, name, stand_in):
        path = self.path / "bin" / name
        path.parent.mkdir(exist_ok=True)
        shutil.copy(Path(__file__).parent / "fakes" / "start" / f"{stand_in}.sh", path)
        path.chmod(0o755)

    def places(self):
        found = {"SERVICE": str(self.path / "service"), "SLEPT": str(self.path / "slept")}
        return {**os.environ, **found, "PATH": f"{self.path / 'bin'}{os.pathsep}{os.environ['PATH']}"}

    def run_with_programs(self, *command, more):
        places = {**self.places(), **more}
        return subprocess.run(command, env=places, input="fresh\n", capture_output=True, text=True, timeout=20, check=False)

    def test_the_old_voice_stops_before_anything_can_fail(self):
        (self.path / "service").write_text("on")
        self.program("id", "zero")
        self.program("apt-get", "fail")
        self.program("systemctl", "stop_unit")
        done = self.run_with_programs("bash", str(BOX / "install.sh"), more={})
        self.assertEqual((done.returncode, (self.path / "service").read_text().strip()), (1, "off"))

    def test_the_installer_touches_nothing_when_its_base_lacks_a_name(self):
        shutil.copy(BOX / "install.sh", self.path / "install.sh")
        self.program("id", "zero")
        self.program("apt-get", "fail")
        self.program("systemctl", "stop_unit")
        base = (BOX / "base.sh").read_text(encoding="utf-8")
        for name in ("account", "box", "group", "guard", "home", "target", "units"):
            with self.subTest(name):
                (self.path / "service").write_text("on")
                (self.path / "base.sh").write_text(f"{base}\nunset {name}\n", encoding="utf-8")
                done = self.run_with_programs("bash", str(self.path / "install.sh"), more={})
                self.assertNotEqual(done.returncode, 0)
                self.assertRegex(done.stderr, rf"install\.sh.*\b{name}\b")
                self.assertEqual((self.path / "service").read_text(), "on")

    def test_the_room_gets_no_tools_that_nobody_can_check(self):
        self.program("docker", "room_docker")
        for names, code in (("  - web\n  - no_mcp", 0), ('["web","vision","no_mcp"]', 0), ("  - web", 1), ("  - all\n  - no_mcp", 1), ("  - web\n  - door\n  - no_mcp", 1), ("  - '*'\n  - no_mcp", 1), ("", 1)):
            with self.subTest(names):
                header = self.path / "room.header"
                header.unlink(missing_ok=True)
                done = self.run_with_programs("bash", str(BOX / "room/room.sh"), str(header), more={"LIST": names})
                self.assertEqual((done.returncode, header.exists()), (code, not code), done.stderr)

    def test_a_new_key_keeps_the_other_lines_of_the_profile(self):
        (self.path / ".env").write_text("SEARCH_KEY=mine\nAPI_SERVER_KEY=old\nOLLAMA_API_KEY=old\n")
        done = self.run_with_programs("sh", str(BOX / "room/key.sh"), str(self.path), more={"OLLAMA_API_KEY": "new", "OLLAMA_BASE_URL": "http://m"})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted((self.path / ".env").read_text().split()), ["API_SERVER_KEY=fresh", "OLLAMA_API_KEY=new", "OLLAMA_BASE_URL=http://m", "SEARCH_KEY=mine"])

    def start_with(self, broken):
        (self.path / "service").write_text("on")
        self.program("walle-voice", "voice_check")
        self.program("systemctl", "start_unit")
        places = {**self.places(), "BROKEN": broken}
        done = subprocess.run(["bash", str(BOX / "start.sh"), "voice"], env=places, capture_output=True, timeout=20, check=False)
        return done.returncode, (self.path / "service").read_text().strip()

    def test_a_failed_deploy_leaves_nobody_listening(self):
        for broken in ("settings", "check", "start"):
            with self.subTest(broken):
                self.assertEqual(self.start_with(broken), (1, "off"))
        self.assertEqual(self.start_with("nothing"), (0, "on"))

    def test_the_daily_cleaning_waits_for_the_container_and_says_when_it_failed(self):
        self.program("sleep", "sleep_count")
        self.program("docker", "forget_docker")
        for code, waits, ends in ((0, 2, 0), (1, 0, 1), (0, 1000, 1)):
            with self.subTest(code=code, waits=waits):
                (self.path / "slept").write_text("")
                done = self.run_with_programs("bash", str(BOX / "room/forget.sh"), more={"CODE": str(code), "WAITS": str(waits)})
                self.assertEqual((done.returncode, bool(done.stderr)), (ends, bool(ends)), done.stderr)


class Forget(Room):
    def setUp(self):
        super().setUp()
        self.data = self.path / "data"
        self.room = self.data / "profiles/room"
        self.store(self.data)
        self.store(self.room)
        self.gateway = sqlite3.connect(self.room / "state.db")
        self.addCleanup(self.gateway.close)
        self.gateway.execute(READ).fetchone()

    def store(self, folder):
        for name in ("sessions", "logs"):
            (folder / name).mkdir(parents=True)
        with closing(sqlite3.connect(folder / "state.db")) as base:
            base.execute("PRAGMA journal_mode=WAL")
            base.executescript(TABLES)

    def asked(self, folder, name, days):
        """
        Args:
            folder: the profile.
            name: id of the session.
            days: how old it, its request and its lines in the log are.
        """
        when = time.time() - days * 86400
        with closing(sqlite3.connect(folder / "state.db")) as base:
            base.execute(ADD_SESSION, (name, when, when if days < 5 else None))
            base.execute(ADD_MESSAGE, (name, f"secret-{name}"))
            base.commit()
        request = folder / f"sessions/request_dump_{name}.json"
        request.write_text(f"secret-{name}")
        os.utime(request, (when, when))
        with (folder / "logs/agent.log").open("a") as log:
            log.write(f"{datetime.fromtimestamp(when):%Y-%m-%d %H:%M:%S},123 INFO secret-{name}\nsecond line of secret-{name}\n")

    def left(self, folder):
        files = [folder / "state.db", folder / "state.db-wal", folder / "logs/agent.log", *(folder / "sessions").iterdir()]
        return {found.decode() for file in files if file.exists() for found in re.findall(rb"secret-(\w+)", file.read_bytes())}

    def forget(self):
        command = [sys.executable, "-I", str(BOX / "room/forget.py"), str(self.data)]
        done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
        for words in ("secret", "a title with"):
            self.assertNotIn(words, done.stdout + done.stderr)
        self.complaint = done.stderr
        return done.returncode

    def told(self):
        path = self.path / "told"
        return path.read_text() if path.exists() else ""

    def test_every_text_older_than_a_day_goes_and_nobody_else_is_touched(self):
        for name, days in (("young", 0.5), ("old", 1.5), ("older", 9)):
            self.asked(self.room, name, days)
            self.asked(self.data, name, days)
        self.assertEqual(self.forget(), 0)
        self.assertEqual(self.left(self.room), {"young"})
        self.assertEqual(self.left(self.data), {"young", "old", "older"})
        self.assertEqual({line.split()[:2] == ["-p", "room"] for line in self.told().splitlines()}, {True})

    def test_a_question_that_cannot_go_is_named_after_two_days(self):
        self.asked(self.room, "busy", 1.5)
        (self.path / "locked-busy").touch()
        self.assertEqual(self.forget(), 0)
        self.asked(self.room, "stuck", 2.5)
        (self.path / "locked-stuck").touch()
        self.assertEqual(self.forget(), 1)
        (self.path / "locked-stuck").unlink()
        self.assertEqual(self.forget(), 0)

    def test_a_question_that_cannot_go_is_told_from_the_first_night_on(self):
        for name in ("busy", "gone"):
            self.asked(self.room, name, 1.5)
        (self.path / "locked-busy").touch()
        self.assertEqual((self.forget(), self.left(self.room)), (0, {"busy"}))
        self.assertIn("1 questions are older than a day", self.complaint)
        (self.path / "locked-busy").unlink()
        self.assertEqual((self.forget(), self.complaint), (0, ""))

    def test_deleted_words_that_stay_in_the_file_are_a_failure(self):
        (self.path / "locked-optimize").touch()
        self.assertEqual(self.forget(), 1)

    def test_words_that_stay_beside_the_file_are_a_failure(self):
        self.asked(self.room, "old", 1.5)
        self.gateway.execute("BEGIN")
        self.gateway.execute(READ).fetchone()
        self.assertEqual(self.forget(), 1)
        self.gateway.commit()
        self.assertEqual((self.forget(), self.left(self.room)), (0, set()))

    def test_without_the_profile_nothing_happens_and_it_says_so(self):
        self.asked(self.data, "old", 3)
        shutil.rmtree(self.room)
        self.assertEqual((self.forget(), self.told(), self.left(self.data)), (1, "", {"old"}))

    def test_a_link_never_leads_to_the_chats_of_others(self):
        self.asked(self.data, "old", 3)
        for part in ("", "state.db", "sessions", "logs"):
            with self.subTest(part):
                shutil.rmtree(self.room, ignore_errors=True)
                self.store(self.room)
                link = self.room / part
                link.rename(self.path / f"aside-{part}")
                link.symlink_to(self.data / part)
                self.assertEqual((self.forget(), self.told(), self.left(self.data)), (1, "", {"old"}))
                link.unlink()

    def test_a_time_nobody_can_read_is_a_failure(self):
        for days in (-3, "yesterday"):
            with self.subTest(days), closing(sqlite3.connect(self.room / "state.db")) as base:
                when = days if isinstance(days, str) else time.time() - days * 86400
                base.execute(NO_SESSIONS)
                base.execute(ADD_SESSION, ("odd", when, None))
                base.commit()
                self.assertEqual((self.forget(), self.told()), (1, ""))

    def test_a_room_nobody_asked_yet_is_fine(self):
        (self.room / "state.db").unlink()
        self.assertEqual((self.forget(), self.told()), (0, ""))


if __name__ == "__main__":
    unittest.main()
