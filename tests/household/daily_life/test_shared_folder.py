import json
import os
import stat
import tempfile
import time
from pathlib import Path
from unittest import mock

from walle_guest import holders, proof, shared

from .stubs import _cloud as cloud
from .test_guest import CODE, OTHER, RESIDENT, GuestCase

SECRET = "word-of-root"


class TestSharedFolder(GuestCase):
    def setUp(self):
        super().setUp()
        self.secret = self.root / "secret"
        self.secret.write_text(SECRET, encoding="utf-8")
        self.secret.chmod(0o600)
        self.run_dir = self.root / "run" / "walle"
        self.run_dir.mkdir()

    def closed(self):
        self.assertFalse(self.ears.exists())
        self.assertFalse((self.root / "memories").stat().st_mode & 0o222)
        self.assertNotIn(SECRET, (self.root / "etc" / "tmpfiles.d" / "walle-guest.conf").read_text(encoding="utf-8"))

    def test_broken_files_do_not_stop_guest_mode(self):
        spoilers = {
            "mute is no text": lambda: self.mute.write_bytes(b"\xff\xfe"),
            "mute is a link": lambda: self.mute.symlink_to(self.secret),
            "state is deep": lambda: self.state_file.write_text("[" * 200_000, encoding="utf-8"),
            "state is a pipe": lambda: os.mkfifo(self.state_file),
            "state is a list": lambda: self.state_file.write_text("[1]", encoding="utf-8"),
        }
        for name, spoil in spoilers.items():
            with self.subTest(name=name):
                spoil()
                self.call("on")
                self.closed()
                self.off()
                self.mute.unlink(missing_ok=True)
                self.state_file.unlink()

    def test_a_folder_in_place_of_a_file_does_not_stop_guest_mode(self):
        for path in (self.mute, self.state_file):
            with self.subTest(path=path.name):
                self.state_file.unlink(missing_ok=True)
                path.mkdir()
                self.call("on")
                self.assertFalse(self.ears.exists())
                self.assertFalse((self.root / "memories").stat().st_mode & 0o222)
                self.assertTrue((self.root / "etc" / "tmpfiles.d" / "walle-guest.conf").exists())
                self.call("off", "--sender", RESIDENT, "--code", self.ask(RESIDENT))
                path.rmdir()
                self.works("keep")
                self.assertTrue(self.ears.exists())

    def test_a_forged_time_does_not_change_the_boot_rule(self):
        forged = {"state": "guest", "since": 'x", "state": "idle', "by": "ears"}
        self.state_file.write_text(json.dumps(forged), encoding="utf-8")
        self.works("on")
        self.assertNotIn("idle", (self.root / "etc" / "tmpfiles.d" / "walle-guest.conf").read_text(encoding="utf-8"))

    def test_a_link_in_place_of_a_new_file_opens_nothing(self):
        mkstemp = tempfile.mkstemp

        def swapped(**places):
            handle, name = mkstemp(**places)
            Path(name).unlink()
            Path(name).symlink_to(self.secret)
            return handle, name

        with mock.patch.object(shared.tempfile, "mkstemp", swapped):
            self.call("on")
        self.assertEqual(0o600, stat.S_IMODE(self.secret.stat().st_mode))

    def test_nobody_else_reaches_what_guest_mode_keeps(self):
        self.works("on")
        self.assertEqual(0o700, stat.S_IMODE((self.root / "var").stat().st_mode))


class TestWrongCodes(GuestCase):
    def setUp(self):
        super().setUp()
        self.works("on")
        self.now = time.time()
        clock = self.enterContext(mock.patch.object(proof.time, "time"))
        clock.side_effect = lambda: self.now

    def ask(self, sender):
        self.fails("off", "--sender", sender)
        own = [text for (chat,), text in cloud.sent(self.root) if chat == sender.replace("@", "!")]
        return CODE.search(own[-1])[0]

    def spoil(self, sender):
        """
        Args:
            sender: chat id of a resident, whose next code is used up with wrong tries.
        """
        code = self.ask(sender)
        wrong = f"{(int(code) + 1) % 10**6:06}"
        for _ in range(proof.TRIES):
            self.fails("off", "--sender", sender, "--code", wrong)

    def chats(self):
        return [chat for (chat,), _text in cloud.sent(self.root)]

    def test_every_used_up_code_makes_the_next_one_later(self):
        for minutes in (2, 4, 8):
            with self.subTest(minutes=minutes):
                self.spoil(RESIDENT)
                before = len(self.chats())
                self.now += minutes * 60 - 1
                self.fails("off", "--sender", RESIDENT)
                self.assertEqual(before, len(self.chats()))
                self.now += 1
        self.works("off", "--sender", OTHER, "--code", self.ask(OTHER))

    def test_a_resident_never_waits_longer_than_an_hour(self):
        for _ in range(12):
            self.spoil(RESIDENT)
            self.now += 3600
        self.off()

    def test_the_household_hears_of_many_wrong_codes(self):
        for _ in range(3):
            self.spoil(RESIDENT)
            self.now += 3600
        self.assertNotIn("matrix:!all:example.org", self.chats())
        self.off()
        self.assertIn("matrix:!all:example.org", self.chats())


class TestMemory(GuestCase):
    def test_old_files_and_folders_take_nothing_new_and_open_again(self):
        old = self.root / "memories" / "people" / "old.md"
        old.parent.mkdir()
        old.touch()
        outside = self.root / "outside"
        outside.touch()
        (self.root / "memories" / "link.md").symlink_to(outside)
        paths = (old, old.parent, outside)
        before = [path.stat().st_mode for path in paths]
        self.assertIn("link.md", self.fails("on"))
        self.assertFalse((old.stat().st_mode | old.parent.stat().st_mode) & 0o222)
        self.assertEqual(before[-1], outside.stat().st_mode)
        old.chmod(0o644)
        self.fails("status")
        self.off()
        self.assertEqual(before, [path.stat().st_mode for path in paths])


class TestHolders(GuestCase):
    def test_a_thread_that_outlives_the_first_one_is_seen(self):
        process = self.root / "proc" / "77"
        for thread in ("77", "78"):
            (process / "task" / thread / "fd").mkdir(parents=True)
            (process / "task" / thread / "maps").touch()
        (process / "comm").write_text("filming\n", encoding="utf-8")
        (process / "task" / "78" / "fd" / "3").symlink_to(self.camera)
        found, hidden = holders.scan([str(self.camera)], self.root / "proc", {})
        self.assertEqual(([77], 0), ([holder.pid for holder in found], hidden))

    def test_a_config_without_devices_proves_nothing(self):
        text = self.config.read_text(encoding="utf-8")
        line = next(line for line in text.splitlines() if line.startswith("devices"))
        self.config.write_text(text.replace(line, "devices = []"), encoding="utf-8")
        self.fails("status")

    def test_a_second_config_is_refused(self):
        self.works("on")
        other = Path(self.root / "other.toml")
        other.write_text(self.config.read_text(encoding="utf-8").replace(RESIDENT, "matrix:@guest:example.org"), encoding="utf-8")
        self.fails("--config", str(other), "off", "--sender", "matrix:@guest:example.org")
        self.works("status")
