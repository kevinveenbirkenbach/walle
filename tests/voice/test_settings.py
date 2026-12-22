import copy
import json
import os
import shutil
import subprocess
import sys
import threading
import unittest
from pathlib import Path

from scripts.voice import config, state
from scripts.voice.turn import is_quiet
from tests.voice.room import EXAMPLE, Room

ROOT = Path(__file__).resolve().parents[2]
BOX = ROOT / "scripts/voice/box"


class Settings(Room):
    def fails_with(self, name):
        with self.assertRaises(config.ConfigError) as caught:
            self.config()
        self.assertIn(name, str(caught.exception))

    def test_the_example_only_asks_for_a_sign(self):
        with self.assertRaises(config.ConfigError) as caught:
            config.load(EXAMPLE)
        self.assertIn("panel.light", str(caught.exception))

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
        ):
            with self.subTest(f"{table}.{name}"):
                self.settings = copy.deepcopy(whole)
                self.settings[table][name] = value
                self.fails_with(f"{table}.{name}")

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
        command = [sys.executable, "-m", "scripts.voice", *places, *arguments]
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
        for name in ("models", "room", "start"):
            with self.subTest(name):
                failed = subprocess.run(["bash", str(BOX / f"{name}.sh")], capture_output=True, text=True, timeout=20, check=False)
                self.assertNotEqual(failed.returncode, 0)
                self.assertTrue(failed.stderr)


class Start(Room):
    def program(self, name, text):
        path = self.path / "bin" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"#!/bin/sh\n{text}\n")
        path.chmod(0o755)

    def run_with_programs(self, *command, more):
        places = {**os.environ, "PATH": f"{self.path / 'bin'}{os.pathsep}{os.environ['PATH']}", **more}
        return subprocess.run(command, env=places, input="fresh\n", capture_output=True, text=True, timeout=20, check=False)

    def test_the_old_voice_stops_before_anything_can_fail(self):
        (self.path / "service").write_text("on")
        self.program("id", "echo 0")
        self.program("apt-get", "exit 1")
        self.program("systemctl", f'[ "$1" != disable ] || echo off > "{self.path}/service"')
        done = self.run_with_programs("bash", str(BOX / "install.sh"), more={})
        self.assertEqual((done.returncode, (self.path / "service").read_text().strip()), (1, "off"))

    def test_the_room_gets_no_tools_that_nobody_can_check(self):
        self.program("docker", 'case "$*" in *"get platform_toolsets.api_server"*) printf "%s\\n" "$LIST" ;; *"config get"*) echo x ;; *"sh -c"*) cat >/dev/null ;; esac')
        for names, code in (("  - web\n  - no_mcp", 0), ('["web","vision","no_mcp"]', 0), ("  - web", 1), ("  - all\n  - no_mcp", 1), ("  - web\n  - door\n  - no_mcp", 1), ("  - '*'\n  - no_mcp", 1), ("", 1)):
            with self.subTest(names):
                header = self.path / "room.header"
                header.unlink(missing_ok=True)
                done = self.run_with_programs("bash", str(BOX / "room.sh"), str(header), more={"LIST": names})
                self.assertEqual((done.returncode, header.exists()), (code, not code), done.stderr)

    def test_a_new_key_keeps_the_other_lines_of_the_profile(self):
        (self.path / ".env").write_text("SEARCH_KEY=mine\nAPI_SERVER_KEY=old\nOLLAMA_API_KEY=old\n")
        done = self.run_with_programs("sh", str(BOX / "key.sh"), str(self.path), more={"OLLAMA_API_KEY": "new", "OLLAMA_BASE_URL": "http://m"})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted((self.path / ".env").read_text().split()), ["API_SERVER_KEY=fresh", "OLLAMA_API_KEY=new", "OLLAMA_BASE_URL=http://m", "SEARCH_KEY=mine"])

    def start_with(self, broken):
        (self.path / "service").write_text("on")
        self.program("walle-voice", f'[ "$1" != "{broken}" ]')
        self.program("systemctl", f"""case "$1" in
  enable) echo on > "{self.path}/service"; [ "{broken}" != start ] ;;
  disable) echo off > "{self.path}/service" ;;
esac""")
        places = {**os.environ, "PATH": f"{self.path / 'bin'}{os.pathsep}{os.environ['PATH']}"}
        done = subprocess.run(["bash", str(BOX / "start.sh"), "voice"], env=places, capture_output=True, timeout=20, check=False)
        return done.returncode, (self.path / "service").read_text().strip()

    def test_a_failed_deploy_leaves_nobody_listening(self):
        for broken in ("settings", "check", "start"):
            with self.subTest(broken):
                self.assertEqual(self.start_with(broken), (1, "off"))
        self.assertEqual(self.start_with("nothing"), (0, "on"))


if __name__ == "__main__":
    unittest.main()
