import configparser
import contextlib
import getpass
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from homedisk import adopt, attached, contents, home, prepare
from homedisk.host import RefusedError

from .disks import device

DEVICE = "dev-disk-by\\x2duuid-1234.device"
BOX_ROOT = 1000000
IDENTITY = "3298b700-e11f-4e60-8c80-0de0feeae57b"


class HomeCase(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("MOUNT", "UNITS", "KEYS"):
            place = self.folder / name
            place.mkdir(mode=0o755)
            self.enterContext(mock.patch.object(home, name, place))
        self.enterContext(mock.patch.object(home, "MAPPER", self.folder / "mapper"))
        self.output = self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def plug(self, **fields):
        """
        Args:
            fields: what lsblk says about the disk.

        Returns:
            A disk of 3 MiB in a file; self.listed is what lsblk says about it
            from then on, self.number is the file with its number.
        """
        path = self.folder / "sda"
        path.write_bytes(bytes(3 * attached.EDGE))
        self.number = self.folder / "block" / "sda" / "diskseq"
        self.number.parent.mkdir(parents=True)
        self.number.write_text("7\n")
        disk = device("sda", path=str(path), size=3 * attached.EDGE, **fields)
        self.listed = {**disk}
        for name, stand_in in (
            ("BLOCK", self.folder / "block"),
            ("lsblk", lambda *_paths: [{**self.listed}]),
            ("run", mock.Mock()),
        ):
            self.enterContext(mock.patch.object(attached, name, stand_in))
        return disk

    def after(self, change, answer):
        """
        Args:
            change: function that runs while the owner types.
            answer: what the owner types.

        Returns:
            A stand-in for the function that asks.
        """

        def typed(_prompt):
            change()
            return answer

        return typed

    def swaps(self, disk):
        """
        Args:
            disk: what plug returned.

        Returns:
            Ways another disk can take its place, by their names.
        """

        def write(offset):
            with open(disk["path"], "r+b") as file:
                file.seek(offset)
                file.write(b"another")

        return {
            "its number": lambda: self.number.write_text("8\n"),
            "its label": lambda: self.listed.update(label="Photos"),
            "its UUID": lambda: self.listed.update(uuid="1234"),
            "its beginning": lambda: write(4096),
            "its end": lambda: write(3 * attached.EDGE - 512),
        }


class UnitsTest(HomeCase):
    def setUp(self):
        super().setUp()
        self.attempt = self.enterContext(mock.patch.object(home, "attempt"))
        self.enterContext(mock.patch.object(home, "run", return_value=f"{DEVICE}\n"))

    def unit(self, name):
        parser = configparser.ConfigParser(interpolation=None, strict=True)
        parser.optionxform = str
        parser.read_string((home.UNITS / name).read_text(encoding="utf-8"))
        return parser

    def test_nothing_but_the_disk_itself_depends_on_the_home(self):
        home.write_units(IDENTITY, "ext4")
        for path in home.UNITS.rglob("*.*"):
            if path.is_file():
                with self.subTest(unit=path.name):
                    text = path.read_text(encoding="utf-8")
                    self.assertNotIn("RequiredBy", text)
                    self.assertNotIn("$", text)
        mount = self.unit(home.MOUNT_UNIT)
        self.assertIn("nofail", mount["Mount"]["Options"].split(","))
        self.assertEqual(
            mount["Install"]["WantedBy"].split(), ["multi-user.target", DEVICE]
        )
        self.assertIn("incus.service", mount["Unit"]["Before"].split())

    def test_the_wait_for_a_missing_disk_ends(self):
        home.write_units(IDENTITY, "ext4")
        wait = self.unit(f"{DEVICE}.d/homedisk.conf")
        self.assertEqual(wait["Unit"]["JobRunningTimeoutSec"], "30s")

    def test_the_units_name_the_key_the_disk_and_its_file_system(self):
        home.write_units(IDENTITY, "btrfs")
        start = self.unit("homedisk-unlock.service")["Service"]["ExecStart"].split()
        self.assertIn(str(home.key_of(IDENTITY)), start)
        self.assertIn(f"/dev/disk/by-uuid/{IDENTITY}", start)
        self.assertEqual(self.unit(home.MOUNT_UNIT)["Mount"]["Type"], "btrfs")

    def test_a_unit_that_still_counts_as_running_is_stopped_first(self):
        home.write_units(IDENTITY, "ext4")
        stopped = [
            name
            for call in self.attempt.call_args_list
            if call.args[0][:2] == ["systemctl", "stop"]
            for name in call.args[0][2:]
        ]
        self.assertIn("homedisk-unlock.service", stopped)

    def test_another_home_leaves_no_wait_for_the_old_disk(self):
        home.write_units(IDENTITY, "ext4")
        old = home.UNITS / f"{DEVICE}.d" / "homedisk.conf"
        with mock.patch.object(home, "run", return_value="dev-new.device\n"):
            home.write_units(IDENTITY, "ext4")
        self.assertFalse(old.exists())
        self.assertTrue((home.UNITS / "dev-new.device.d" / "homedisk.conf").exists())

    def test_a_file_of_somebody_else_for_another_disk_stays(self):
        other = home.UNITS / "dev-other.device.d" / "homedisk.conf"
        other.parent.mkdir()
        other.write_text("[Unit]\nJobRunningTimeoutSec=5min\n")
        home.write_units(IDENTITY, "ext4")
        self.assertIn("5min", other.read_text())

    def test_a_unit_of_somebody_else_is_neither_stopped_nor_replaced(self):
        for name in (home.MOUNT_UNIT, home.UNLOCK_UNIT, f"{DEVICE}.d/homedisk.conf"):
            unit = home.UNITS / name
            for foreign in ("text", "link"):
                with self.subTest(name=name, foreign=foreign):
                    unit.parent.mkdir(exist_ok=True)
                    if foreign == "text":
                        unit.write_text("[Unit]\nDescription=mine\n")
                    else:
                        unit.symlink_to(os.devnull)
                    self.assertRaises(RefusedError, home.write_units, IDENTITY, "ext4")
                    self.attempt.assert_not_called()
                    self.assertEqual(unit.is_symlink(), foreign == "link")
                    unit.unlink()


class FoldersTest(HomeCase):
    def test_the_box_owns_the_media_folders_and_nothing_else(self):
        with mock.patch("os.chown") as chown:
            home.make_folders(BOX_ROOT, getpass.getuser())
        owners = {
            str(call.args[0].relative_to(home.MOUNT)): call.args[1]
            for call in chown.call_args_list
        }
        media = {f"shared/{kind}": BOX_ROOT for kind in home.KINDS}
        self.assertEqual(owners, {".": 0, "shared": 0, "backup": 0, **media})

    def test_nobody_but_root_opens_backup_or_writes_beside_the_media(self):
        home.MOUNT.chmod(0o777)
        with mock.patch("os.chown"):
            home.make_folders(BOX_ROOT, getpass.getuser())
        for name, mode in ((".", 0o755), ("shared", 0o755), ("backup", 0o700)):
            with self.subTest(name=name):
                self.assertEqual((home.MOUNT / name).stat().st_mode & 0o7777, mode)

    def test_who_was_kept_out_of_an_old_disk_stays_out(self):
        admin = home.pwd.getpwnam(getpass.getuser()).pw_gid
        for before in (0o700, 0o750, 0o705, 0o701, 0o770):
            home.MOUNT.chmod(before)
            with self.subTest(before=oct(before)), mock.patch("os.chown") as chown:
                home.make_folders(BOX_ROOT, getpass.getuser())
                self.assertEqual(chown.call_args_list[0].args, (home.MOUNT, 0, admin))
                self.assertEqual(home.MOUNT.stat().st_mode & 0o7777, 0o710)


class ReadyTest(HomeCase):
    def setUp(self):
        super().setUp()
        self.encrypted = {str(home.KEYS.parent), str(home.KEYS)}
        self.asked = []
        self.enterContext(mock.patch.object(home, "run", self.answer))

    def answer(self, command):
        self.asked.append(command[0])
        if command[0] == "findmnt":
            return f"{command[-1]}\n"
        return "crypt\ndisk\n" if command[-1] in self.encrypted else "part\ndisk\n"

    def assert_refused(self):
        self.assertRaises(RefusedError, home.refuse_unready)

    def test_the_key_goes_only_to_an_encrypted_disk(self):
        home.refuse_unready()
        self.encrypted.remove(str(home.KEYS))
        self.assert_refused()
        home.KEYS.rmdir()
        home.refuse_unready()
        self.encrypted.clear()
        self.assert_refused()

    def test_a_folder_for_keys_that_leads_elsewhere_is_refused(self):
        elsewhere = self.folder / "elsewhere"
        home.KEYS.rename(elsewhere)
        for target in (elsewhere, self.folder / "nowhere"):
            with self.subTest(target=target):
                home.KEYS.symlink_to(target)
                self.assert_refused()
                home.KEYS.unlink()

    def test_a_folder_for_keys_that_others_can_change_is_refused(self):
        home.KEYS.chmod(0o775)
        self.assert_refused()

    def test_a_second_home_is_refused(self):
        home.MAPPER.touch()
        self.assert_refused()

    def test_a_unit_of_somebody_else_is_refused_before_anything_is_lost(self):
        (home.UNITS / home.MOUNT_UNIT).write_text("[Mount]\nWhat=/dev/sdx\n")
        self.assert_refused()

    def test_what_lies_under_the_mount_never_reaches_the_box(self):
        shared = home.MOUNT / "shared"
        shared.mkdir(mode=0o755)
        home.refuse_unready()
        for name in ("shared/tax.pdf", "shared/films", "backup"):
            with self.subTest(name=name):
                (home.MOUNT / name).mkdir()
                self.assert_refused()
                self.assertRaises(RefusedError, home.start)
                self.assertNotIn("systemctl", self.asked)
                (home.MOUNT / name).rmdir()

    def test_a_folder_under_the_mount_that_leads_elsewhere_is_refused(self):
        elsewhere = self.folder / "elsewhere"
        elsewhere.mkdir()
        for name in ("shared", "."):
            place = home.MOUNT / name
            with self.subTest(name=name):
                if place.exists():
                    place.rmdir()
                place.symlink_to(elsewhere)
                self.assert_refused()
                place.unlink()
                home.MOUNT.mkdir(exist_ok=True)

    def test_a_folder_under_the_mount_that_others_can_change_is_refused(self):
        (home.MOUNT / "shared").mkdir()
        (home.MOUNT / "shared").chmod(0o777)
        self.assert_refused()


class ForeignDiskTest(HomeCase):
    def test_text_in_place_of_a_uuid_never_becomes_a_path(self):
        self.assertEqual(home.key_of(IDENTITY).parent, home.KEYS)
        for text in ("../../etc/ssh/key", f"{IDENTITY}\nExecStartPre=/bin/x", "", "/x"):
            with self.subTest(text=text):
                self.assertRaises(RefusedError, home.key_of, text)

    def test_a_shared_folder_with_private_things_is_refused(self):
        (self.folder / "shared" / "films").mkdir(parents=True)
        home.refuse_folders(self.folder)
        (self.folder / "shared" / "Tax 2025").mkdir()
        with self.assertRaises(RefusedError) as caught:
            home.refuse_folders(self.folder)
        self.assertNotIn("Tax", str(caught.exception))

    def test_folders_that_come_back_with_the_journal_close_the_disk_again(self):
        def replay():
            (home.MOUNT / "shared").mkdir()
            (home.MOUNT / "shared" / "films").symlink_to("/etc")

        with (
            mock.patch.object(home, "write_units"),
            mock.patch.object(home, "start", side_effect=replay),
            mock.patch.object(home, "close") as close,
            mock.patch("os.chown") as chown,
        ):
            self.assertRaises(
                RefusedError, home.finish, IDENTITY, "ext4", BOX_ROOT, "admin"
            )
        close.assert_called_once()
        chown.assert_not_called()


class AdoptTest(HomeCase):
    def setUp(self):
        super().setUp()
        self.disk = self.plug(serial="OLD", fstype="crypto_LUKS", uuid=IDENTITY)
        self.disks = [self.disk]
        self.attempt = mock.Mock(return_value=self.ended(0))
        self.finish = mock.Mock()
        self.typed = mock.Mock(return_value="passphrase")
        for place, name, stand_in in (
            (adopt, "choose", lambda _serial: self.disk),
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
        self.assertRaises(FileExistsError, home.write_key, IDENTITY)
        self.assertEqual(key.read_bytes(), b"the only key of the other disk")

    def test_a_key_the_disk_did_not_take_does_not_stay(self):
        self.attempt.return_value = self.ended(1)
        self.assertRaises(RefusedError, self.adopt)
        self.assertFalse(home.key_of(IDENTITY).exists())
        self.finish.assert_not_called()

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

    def test_a_copy_plugged_in_during_the_question_is_refused(self):
        copy = device("sdb", fstype="crypto_LUKS", uuid=IDENTITY)
        self.typed.side_effect = self.after(lambda: self.disks.append(copy), "x")
        self.assertRaises(RefusedError, self.adopt)
        self.attempt.assert_not_called()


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


class PrepareTest(HomeCase):
    def setUp(self):
        super().setUp()
        self.disk = self.plug(serial="BIG")
        self.failing = None
        self.commands = []
        for name, stand_in in (
            ("choose", mock.Mock(return_value=self.disk)),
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
