from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from tvgames import game, pads, platforms

from tests.household.tv_games.box import BOX

PAD = "7cdb000000000000 0 0 0 0"
KEYBOARD = "1000000000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe"


class PadTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.nodes = Path(folder.name) / "dev"
        self.system = Path(folder.name) / "sys"
        self.nodes.mkdir()

    def plug(self, name, keys):
        (self.nodes / name).write_bytes(b"")
        described = self.system / name / "device/capabilities"
        described.mkdir(parents=True)
        (described / "key").write_text(f"{keys}\n", encoding="ascii")

    def test_only_a_gamepad_this_box_got_counts(self):
        self.plug("event0", KEYBOARD)
        self.plug("event3", PAD)
        self.plug("event7", "3ff00000000 0 0 0 0")
        (self.nodes / "event7").unlink()
        self.assertEqual(pads.present(self.nodes, self.system), ["event3"])

    def test_no_input_folder_means_no_gamepad(self):
        self.assertEqual(pads.present(self.nodes / "gone", self.system), [])


class WatchTest(unittest.TestCase):
    def watch(self, counts):
        return game.Watch(lambda: counts[0], 60)

    def test_a_lost_gamepad_ends_the_game_after_the_grace_time(self):
        counts = [1]
        watch = self.watch(counts)
        self.assertEqual(watch.verdict(0), "")
        counts[0] = 0
        self.assertEqual([watch.verdict(10), watch.verdict(69), watch.verdict(70)], ["", "", game.PAD_LOST])

    def test_a_gamepad_that_came_back_in_time_starts_the_count_again(self):
        counts = [1]
        watch = self.watch(counts)
        counts[0] = 0
        watch.verdict(10)
        counts[0] = 1
        self.assertEqual(watch.verdict(60), "")
        counts[0] = 0
        self.assertEqual([watch.verdict(75), watch.verdict(134), watch.verdict(135)], ["", "", game.PAD_LOST])

    def test_a_game_that_never_had_a_gamepad_goes_on(self):
        self.assertEqual(self.watch([0]).verdict(10_000), "")

    def test_one_of_two_gamepads_is_enough(self):
        counts = [2]
        watch = self.watch(counts)
        counts[0] = 1
        self.assertEqual(watch.verdict(10_000), "")


class GameTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.rom = self.root / "roms/gbc/It's a (Demo) & more.gbc"
        self.saves = self.root / "saves/gbc"
        self.cores = self.root / "cores"
        for path in (self.rom.parent, self.saves, self.cores, self.root / "bin", self.root / "run"):
            path.mkdir(parents=True)
        self.rom.write_bytes(b"")
        (self.cores / "gambatte_libretro.so").write_bytes(b"")
        self.environment = {
            "PATH": f"{self.root / 'bin'}:/usr/bin:/bin",
            "PYTHONPATH": str(BOX),
            "PYTHONDONTWRITEBYTECODE": "1",
            "XDG_RUNTIME_DIR": str(self.root / "run"),
            "HOME": str(self.root / "home"),
            "MESA_GL_VERSION_OVERRIDE": "3.3",
            "GAMES_NON_FREE": "no",
            "GAMES_SAVES_DIR": str(self.root / "saves"),
            "GAMES_SOUND_DEVICE": "default:CARD=vc4hdmi0",
            "GAMES_PAD_GRACE_SECONDS": "60",
        }
        self.states = self.root / "home/states/gbc"
        self.states.mkdir(parents=True)
        self.resume = self.states / f"{self.rom.stem}.state.auto"
        self.save = self.saves / f"{self.rom.stem}.srm"

    def emulator(self, body):
        program = self.root / "bin/retroarch"
        program.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
        program.chmod(0o755)

    def start(self, *words):
        code = f"import sys; from pathlib import Path; from tvgames import game; game.CORES = Path({str(self.cores)!r}); sys.exit(game.main(sys.argv[1:]))"
        return subprocess.Popen([sys.executable, "-c", code, *words], env=self.environment, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def play(self, body):
        return self.play_with(body, "gbc", str(self.rom))

    def play_with(self, body, *words):
        self.emulator(body)
        running = self.start(*words)
        out, err = running.communicate(timeout=30)
        return running.returncode, out, err

    def test_the_emulator_gets_the_game_the_core_and_the_shared_folder(self):
        code, out, _ = self.play('printf "%s\\n" "$@"; cat "$2"; echo "override=${MESA_GL_VERSION_OVERRIDE-none}"')
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[2:5], ["-L", str(self.cores / "gambatte_libretro.so"), str(self.rom)])
        self.assertIn(f'savefile_directory = "{self.saves}"', lines)
        self.assertIn(f'savestate_directory = "{self.states}"', lines)
        self.assertIn('audio_device = "default:CARD=vc4hdmi0"', lines)
        self.assertIn("override=none", lines)

    def test_the_resume_point_goes_after_a_normal_end(self):
        self.resume.write_bytes(b"old")
        self.assertEqual(self.play("exit 0")[0], 0)
        self.assertFalse(self.resume.exists())

    def test_a_crash_is_reported_and_leaves_no_resume_point_that_crashes_again(self):
        self.save.write_bytes(b"mine")
        code, _, err = self.play(f'echo x >"{self.resume}"; kill -SEGV $$')
        self.assertEqual(code, signal.SIGSEGV)
        self.assertIn(self.rom.name, err)
        self.assertFalse(self.resume.exists())
        self.assertEqual(self.save.read_bytes(), b"mine")

    def stop_in_game(self, body):
        self.emulator(f"end() {{ {body}; }}; trap end TERM; echo ready; while true; do sleep 0.1; done")
        running = self.start("gbc", str(self.rom))
        self.assertEqual(running.stdout.readline(), "ready\n")
        running.terminate()
        running.communicate(timeout=30)
        return running.returncode

    def resumes(self):
        return self.play(f'[ -e "{self.resume}" ] && echo there; exit 0')[1] == "there\n"

    def test_a_stop_from_outside_lets_the_emulator_save_and_keeps_the_resume_point(self):
        self.assertEqual(self.stop_in_game(f'echo x >"{self.resume}"; sleep 0.1; echo x >"{self.save}"; exit 0'), 0)
        self.assertTrue(self.resumes())

    def test_a_stop_that_saved_no_spot_does_not_make_an_old_one_new(self):
        self.save.write_bytes(b"level 1")
        self.resume.write_bytes(b"spot in level 1")
        self.stop_in_game(f'echo "level 9" >"{self.save}"; kill -KILL $$')
        self.assertFalse(self.resumes())

    def test_a_game_that_did_not_start_keeps_the_spot(self):
        self.resume.write_bytes(b"spot")
        self.assertEqual(self.play("exit 1")[0], 1)
        self.assertTrue(self.resumes())

    def test_a_name_that_is_no_unicode_can_be_played(self):
        rom = self.rom.parent / os.fsdecode(b"Pok\xe9.gbc")
        rom.write_bytes(b"")
        self.assertEqual(self.play_with("exit 0", "gbc", rom)[0], 0)

    def test_a_resume_point_older_than_the_save_is_dropped_before_the_start(self):
        for age, kept in ((-60, False), (60, True)):
            self.save.write_bytes(b"save")
            self.resume.write_bytes(b"state")
            now = time.time()
            os.utime(self.save, (now, now))
            os.utime(self.resume, (now + age, now + age))
            with self.subTest(age=age):
                self.assertEqual(self.resumes(), kept)

    def test_what_is_missing_is_named_and_no_emulator_starts(self):
        cases = {
            "game": (("gbc", str(self.root / "gone.gbc")), str(self.root / "gone.gbc")),
            "platform": (("ps9", str(self.rom)), "ps9"),
            "core": (("gba", str(self.rom)), "mgba_libretro.so"),
        }
        for name, (words, named) in cases.items():
            with self.subTest(name=name):
                code, out, err = self.play_with("echo started", *words)
                self.assertEqual((code, out), (1, ""))
                self.assertIn(named, err)
        self.saves.rmdir()
        code, out, err = self.play("echo started")
        self.assertEqual((code, out), (1, ""))
        self.assertIn(str(self.saves), err)

    @unittest.skipIf(os.geteuid() == 0, "root may write every file")
    def test_a_saved_game_that_cannot_be_written_is_named_and_no_emulator_starts(self):
        self.save.write_bytes(b"weeks of work")
        self.save.chmod(0o444)
        code, out, err = self.play("echo started")
        self.assertEqual((code, out), (1, ""))
        self.assertIn(str(self.save), err)
        self.save.chmod(0o644)
        self.assertEqual(self.play("echo started")[:2], (0, "started\n"))

    def test_a_missing_or_wrong_setting_is_named_and_no_emulator_starts(self):
        cases = (
            ("GAMES_SOUND_DEVICE", "", "GAMES_SOUND_DEVICE"),
            ("GAMES_SOUND_DEVICE", 'a"b', "audio_device"),
            ("HOME", "", "HOME"),
            ("GAMES_PAD_GRACE_SECONDS", "", "GAMES_PAD_GRACE_SECONDS"),
            ("GAMES_PAD_GRACE_SECONDS", "a minute", "GAMES_PAD_GRACE_SECONDS"),
        )
        for key, value, named in cases:
            with self.subTest(key=key, value=value):
                kept, self.environment[key] = self.environment[key], value
                code, out, err = self.play("echo started")
                self.environment[key] = kept
                self.assertEqual((code, out), (1, ""))
                self.assertIn(named, err)

    def test_a_game_that_hangs_is_killed(self):
        self.emulator("trap '' TERM; while true; do sleep 0.1; done")
        watch = game.Watch(lambda: 0, 1)
        watch.stop = True
        before = game.END_SECONDS
        game.END_SECONDS = 1
        self.addCleanup(setattr, game, "END_SECONDS", before)
        self.assertEqual(game.play([str(self.root / "bin/retroarch")], self.environment, watch), (game.STOPPED, -signal.SIGKILL))

    def test_every_core_of_the_mapping_is_a_file_name(self):
        for platform in platforms.load(platforms.FILE, non_free=True).values():
            self.assertRegex(platform.core, r"\A[a-z0-9_]+_libretro\.so\Z")


if __name__ == "__main__":
    unittest.main()
