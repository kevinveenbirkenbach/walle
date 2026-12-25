import errno
import json
import os
import re
import subprocess
from unittest import main, mock

from scripts.household.voice.sound import alone
from tests.household.cozmo.privacy import ROOT
from tests.household.cozmo.privacy.home import GUEST, Home


class TestIdleIsEarned(Home):
    def test_a_home_without_a_microphone_opens_the_camera_when_all_is_well(self):
        self.assertFalse(self.camera_opens())
        self.answered()
        self.assertEqual(self.shown(), "idle")
        self.assertTrue(self.camera_opens())

    def test_before_guest_mode_has_answered_the_camera_is_closed(self):
        self.guest_mode("sleep 60")
        self.keeper.step()
        self.assertNotEqual(self.shown(), "idle")
        self.assertFalse(self.camera_opens())

    def test_missing_broken_or_silent_guest_mode_closes_the_camera(self):
        program = self.path / "bin/walle-guest"
        for name, change in (("missing", program.unlink), ("broken", lambda: self.guest_mode("exit 1")), ("no program", lambda: program.write_bytes(b"\0"))):
            with self.subTest(name):
                self.guest_mode("exit 0")
                self.later(5)
                self.assertTrue(self.camera_opens())
                change()
                self.later(5)
                self.assertNotEqual(self.shown(), "idle")
                self.assertFalse(self.camera_opens())

    def test_an_answer_that_never_comes_closes_the_camera(self):
        self.answered()
        self.guest_mode("exec sleep 60")
        for _ in range(11):
            self.now += 1
            self.keeper.step()
        self.assertNotEqual(self.shown(), "idle")
        self.assertFalse(self.camera_opens())

    def test_the_reason_reaches_the_household(self):
        (self.path / "bin/walle-guest").unlink()
        self.answered()
        why = json.loads(self.file.read_text())["why"]
        self.assertTrue(why)
        self.assertIn(why, self.cozmo.camera_refusal())

    def test_a_mute_closes_the_camera_and_an_unmute_opens_it(self):
        self.answered()
        self.keeper.mute.close()
        self.assertFalse(self.camera_opens())
        self.answered()
        self.assertEqual(self.shown(), "muted")
        self.keeper.mute.open()
        self.answered()
        self.assertTrue(self.camera_opens())

    def test_a_guest_sign_of_another_service_stays(self):
        self.answered()
        self.file.write_text(GUEST)
        for _ in range(5):
            self.later(5)
        self.assertEqual(self.file.read_text(), GUEST)
        self.assertFalse(self.camera_opens())

    def test_a_file_nobody_can_read_stays_closed(self):
        self.answered()
        self.file.write_text("{")
        self.later(5)
        self.assertFalse(self.camera_opens())

    def test_a_mute_survives_a_restart(self):
        self.answered()
        self.keeper.mute.close()
        for left in self.run_dir.iterdir():
            left.unlink()
        self.keeper = self.new_keeper()
        self.answered()
        self.assertEqual(self.shown(), "muted")
        self.assertTrue((self.run_dir / "mute").exists())


class TestTheFileDoesNotOutliveItsWriter(Home):
    def test_the_writer_keeps_the_file_fresh(self):
        self.answered()
        self.age(60)
        self.assertFalse(self.camera_opens())
        self.later(1)
        self.assertTrue(self.camera_opens())

    def test_a_dead_writer_closes_the_camera_within_seconds(self):
        self.answered()
        self.age(2)
        self.assertTrue(self.camera_opens())
        self.age(4)
        self.assertFalse(self.camera_opens())

    def test_a_clock_that_was_set_back_closes_the_camera(self):
        self.answered()
        self.age(-3600)
        self.assertFalse(self.camera_opens())

    def test_a_dead_guard_counts_whoever_wrote_the_state(self):
        for state, by in (("hot", "selfcare"), ("idle", "walle-guest")):
            with self.subTest(by):
                self.later(1)
                self.file.write_text(json.dumps({"state": state, "since": "2026-12-24T18:00:00Z", "by": by}))
                self.assertTrue(self.camera_opens())
                self.age(4)
                self.assertFalse(self.camera_opens())

    def test_a_state_with_a_doubt_opens_nothing_until_the_writer_has_looked(self):
        for state in ("hot", "idle"):
            with self.subTest(state):
                (self.run_dir / "mute-guard").unlink(missing_ok=True)
                self.file.write_text(json.dumps({"state": state, "by": "selfcare", "why": "nobody has looked"}))
                self.assertIn("nobody has looked", self.cozmo.camera_refusal())
        self.answered()
        self.assertTrue(self.camera_opens())

    def test_the_file_of_the_voice_needs_no_guard(self):
        self.file.write_text('{"state": "idle", "since": "2026-12-24T18:00:00Z", "by": "voice"}')
        self.assertTrue(self.camera_opens())

    def test_the_end_of_the_writer_closes_the_camera(self):
        for state in ("idle", "hot"):
            with self.subTest(state):
                self.file.write_text(json.dumps({"state": state, "since": "2026-12-24T18:00:00Z", "by": "selfcare"}))
                self.assertTrue(self.camera_opens())
                self.new_keeper().end()
                self.assertFalse(self.camera_opens())

    def test_the_end_of_the_writer_keeps_a_guest_sign(self):
        self.file.write_text(GUEST)
        self.keeper.end()
        self.assertEqual(self.file.read_text(), GUEST)

    def test_a_folder_that_takes_no_file_stops_nothing_and_opens_nothing(self):
        self.file.mkdir()
        self.answered()
        self.assertFalse(self.camera_opens())
        os.rmdir(self.file)
        self.later(1)
        self.assertTrue(self.camera_opens())


    def test_a_full_folder_is_told_once_and_closes_the_camera(self):
        self.answered()
        self.guest_mode("exit 1")
        with mock.patch.object(self.keeper.sheet, "put", side_effect=OSError(errno.ENOSPC, "full")):
            self.later(5)
            self.age(4)
            for _ in range(20):
                self.later(1)
        self.assertEqual(len(self.logs), 1)
        self.assertFalse(self.camera_opens())


    def test_a_folder_that_fails_at_the_start_does_not_stop_the_guard(self):
        with mock.patch.object(alone.Sheet, "recover", side_effect=OSError(errno.ENOSPC, "full")):
            self.keeper = self.new_keeper()
            self.keeper.step()
        self.assertTrue(self.logs)
        self.answered()
        self.assertTrue(self.camera_opens())


class TestTheStepForAMissingFile(Home):
    def test_cozmo_names_a_command_that_exists_and_brings_the_writer(self):
        named = re.search(r"make ([a-z-]+)", self.cozmo.camera_refusal())
        self.assertIsNotNone(named)
        dry = subprocess.run(["make", "--dry-run", named[1]], cwd=ROOT, capture_output=True, text=True, check=False)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertRegex(dry.stdout, r"\bprivacy\b")


class TestOneWriter(Home):
    def test_an_installed_voice_takes_the_file_over_without_a_stale_idle(self):
        self.answered()
        self.voice.touch()
        self.keeper.step()
        self.assertNotEqual(self.shown(), "idle")
        self.assertFalse(self.camera_opens())

    def test_the_file_of_the_voice_is_never_touched(self):
        self.voice.touch()
        for state in ("idle", "muted", "listening"):
            with self.subTest(state):
                text = json.dumps({"state": state, "since": "2026-12-24T18:00:00Z", "by": "voice"})
                self.file.write_text(text)
                before = self.file.stat()
                self.later(5)
                self.keeper.end()
                self.assertTrue(self.camera_opens() or state == "muted")
                self.assertEqual((self.file.read_text(), self.file.stat().st_mtime_ns, self.file.stat().st_ino), (text, before.st_mtime_ns, before.st_ino))

    def test_a_removed_voice_leaves_no_stale_idle(self):
        self.voice.touch()
        self.file.write_text('{"state": "idle", "since": "2026-12-24T18:00:00Z", "by": "voice"}')
        self.keeper = self.new_keeper()
        self.voice.unlink()
        (self.path / "bin/walle-guest").unlink()
        self.answered()
        self.assertFalse(self.camera_opens())


if __name__ == "__main__":
    main()
