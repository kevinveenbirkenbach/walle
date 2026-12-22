import contextlib
import getpass
import subprocess
import unittest
from unittest import mock

from homedisk import adopt, attached, choose, contents, home, prepare
from homedisk.host import RefusedError

from .disks import BOX_ROOT, IDENTITY, HomeCase, device


class OpenedTest(HomeCase):
    def test_only_what_this_run_opened_is_closed_again(self):
        self.enterContext(mock.patch.object(contents, "MAPPINGS", self.folder))
        name = "homedisk-look-sdb"
        (self.folder / name).touch()
        self.enterContext(mock.patch.object(contents, "lsblk", lambda _path: [{}]))
        for status, closed in ((0, 1), (5, 0), (contents.WRONG_PASSPHRASE, 0)):
            ended = subprocess.CompletedProcess([], status, b"", b"")
            with (
                self.subTest(status=status),
                mock.patch.object(contents, "attempt", return_value=ended),
                mock.patch.object(contents, "close") as close,
                contextlib.suppress(RefusedError),
                contents.opened("/dev/sdb", b"passphrase"),
            ):
                pass
            self.assertEqual(close.call_count, closed)

    def test_a_disk_that_was_replaced_is_not_even_looked_at(self):
        disk = self.plug(serial="OLD", label="Photos")
        self.enterContext(mock.patch.object(contents, "run", return_value="1\n"))
        with contents.frozen(disk):
            pass
        self.listed["serial"] = "NEW"
        with self.assertRaises(RefusedError), contents.frozen(disk):
            self.fail("it was opened")


class AdoptTest(HomeCase):
    def setUp(self):
        super().setUp()
        self.disk = self.plug(serial="OLD", fstype="crypto_LUKS", uuid=IDENTITY)
        self.choosing = mock.Mock(return_value=self.disk)
        self.disks = [self.disk]
        self.attempt = mock.Mock(return_value=self.ended(0))
        self.finish = mock.Mock()
        self.typed = mock.Mock(return_value="passphrase")
        for place, name, stand_in in (
            (choose, "choose", self.choosing),
            (adopt, "frozen", contextlib.nullcontext),
            (adopt, "refuse_unfit", mock.Mock(return_value="ext4")),
            (adopt, "attempt", self.attempt),
            (attached, "disks", lambda: self.disks),
            (home, "finish", self.finish),
            (getpass, "getpass", self.typed),
        ):
            self.enterContext(mock.patch.object(place, name, stand_in))

    def ended(self, status):
        return subprocess.CompletedProcess([], status, b"", b"no")

    def adopt(self):
        adopt.adopt("OLD", BOX_ROOT, "admin")

    def test_a_disk_without_a_key_here_gets_one(self):
        self.adopt()
        self.assertIn("luksAddKey", self.attempt.call_args.args[0])
        self.assertEqual(len(home.key_of(IDENTITY).read_bytes()), 64)
        self.finish.assert_called_once()

    def test_a_key_that_opens_another_disk_is_never_replaced(self):
        key = home.key_of(IDENTITY)
        key.write_bytes(b"the only key of the other disk")
        self.attempt.return_value = self.ended(2)
        self.assertRaises(RefusedError, self.adopt)
        self.assertEqual(key.read_bytes(), b"the only key of the other disk")
        self.typed.assert_not_called()
        self.assertRaises(FileExistsError, home.keep_key, home.new_key(IDENTITY))
        self.assertEqual(key.read_bytes(), b"the only key of the other disk")

    def test_a_key_the_disk_did_not_take_does_not_stay(self):
        self.attempt.return_value = self.ended(1)
        self.assertRaises(RefusedError, self.adopt)
        self.assertEqual(list(home.KEYS.iterdir()), [])
        self.finish.assert_not_called()

    def test_a_run_that_was_cut_off_does_not_stop_the_next_one(self):
        for moment in ("fsync", "link"):
            with (
                self.subTest(moment=moment),
                mock.patch.object(home.os, moment, side_effect=OSError("cut off")),
            ):
                self.assertRaises(OSError, self.adopt)
        self.adopt()
        self.assertEqual(list(home.KEYS.iterdir()), [home.key_of(IDENTITY)])

    def test_another_disk_in_its_place_gets_no_key(self):
        for name, swap in self.swaps(self.disk).items():
            with self.subTest(name=name):
                self.typed.side_effect = self.after(swap, "passphrase")
                self.assertRaises(RefusedError, self.adopt)
                self.attempt.assert_not_called()
                self.listed = {**self.disk}

    def test_a_copy_of_the_disk_is_refused_before_any_question(self):
        self.disks.append(device("sdb", fstype="crypto_LUKS", uuid=IDENTITY))
        self.assertRaises(RefusedError, self.adopt)
        self.typed.assert_not_called()

    def test_a_disk_somebody_starts_to_use_during_the_question_is_refused(self):
        self.choosing.side_effect = [self.disk, RefusedError("mounted")]
        self.assertRaises(RefusedError, self.adopt)
        self.attempt.assert_not_called()

    def test_a_copy_plugged_in_during_the_question_is_refused(self):
        copy = device("sdb", fstype="crypto_LUKS", uuid=IDENTITY)
        self.typed.side_effect = self.after(lambda: self.disks.append(copy), "x")
        self.assertRaises(RefusedError, self.adopt)
        self.attempt.assert_not_called()


class PrepareTest(HomeCase):
    def setUp(self):
        super().setUp()
        self.disk = self.plug(serial="BIG")
        self.choosing = mock.Mock(return_value=self.disk)
        self.enterContext(mock.patch.object(choose, "choose", self.choosing))
        self.failing = None
        self.commands = []
        for name, stand_in in (
            ("erase", mock.Mock()),
            ("run", self.run_or_fail),
            ("new_passphrase", lambda: "aa-bb"),
        ):
            self.enterContext(mock.patch.object(prepare, name, stand_in))
        self.finish = self.enterContext(mock.patch.object(home, "finish"))
        self.enterContext(mock.patch.object(prepare.termios, "tcflush"))

    def run_or_fail(self, command, _secret=b""):
        self.commands.append(command)
        if self.failing in command:
            raise RefusedError(f"{self.failing} failed")
        return ""

    def prepare(self, *typed):
        with mock.patch("builtins.input", side_effect=typed):
            prepare.prepare("BIG", BOX_ROOT, "admin")

    def test_only_the_same_serial_typed_again_erases(self):
        for typed in ("", "yes", "big", "BIG BIG"):
            with self.subTest(typed=typed):
                self.assertRaises(RefusedError, self.prepare, typed)
        prepare.erase.assert_not_called()
        self.prepare("BIG", "")
        prepare.erase.assert_called_once()

    def test_a_disk_that_changed_while_the_owner_typed_is_not_erased(self):
        for name, swap in self.swaps(self.disk).items():
            with (
                self.subTest(name=name),
                mock.patch("builtins.input", self.after(swap, "BIG")),
                self.assertRaises(RefusedError),
            ):
                prepare.prepare("BIG", BOX_ROOT, "admin")
            prepare.erase.assert_not_called()
            self.assertEqual(self.commands, [])
            self.listed = {**self.disk}

    def test_a_disk_somebody_starts_to_use_meanwhile_is_not_erased(self):
        self.choosing.side_effect = [self.disk, RefusedError("mounted")]
        self.assertRaises(RefusedError, self.prepare, "BIG")
        prepare.erase.assert_not_called()

    def test_the_passphrase_is_shown_once_the_disk_takes_it(self):
        self.finish.side_effect = RefusedError("no mount")
        for failing in ("open", "mkfs.ext4", "close", None):
            self.failing = failing
            self.output.truncate(0)
            with self.subTest(failing=failing):
                self.assertRaises(RefusedError, self.prepare, "BIG", "")
                self.assertIn("aa-bb", self.output.getvalue())

    def test_a_model_cannot_steer_the_terminal(self):
        prepare.show_loss(device("sda", model="\x1b[2JDisk"))
        self.assertNotIn("\x1b", self.output.getvalue())

    def test_a_home_somebody_else_opened_is_not_closed(self):
        home.MAPPER.touch()
        self.failing = "open"
        self.assertRaises(RefusedError, self.prepare, "BIG", "")
        self.assertNotIn("close", [word for line in self.commands for word in line])


if __name__ == "__main__":
    unittest.main()
