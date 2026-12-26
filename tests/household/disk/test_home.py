import configparser
import getpass
import os
import struct
import unittest
import unittest.mock

from homedisk import __main__ as tool
from homedisk import home
from homedisk.host import RefusedError

from ._disks import BOX_ROOT, IDENTITY, HomeCase

DEVICE = "dev-disk-by\\x2duuid-1234.device"


class UnitsTest(HomeCase):
    def setUp(self):
        super().setUp()
        self.attempt = self.enterContext(unittest.mock.patch.object(home, "attempt"))
        self.enterContext(unittest.mock.patch.object(home, "run", return_value=f"{DEVICE}\n"))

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

    def test_a_unit_is_on_the_disk_before_it_takes_its_name(self):
        flushed = []
        with unittest.mock.patch.object(home.os, "fsync") as fsync:
            fsync.side_effect = lambda _handle: flushed.append(
                {path.suffix for path in home.UNITS.rglob("*") if path.is_file()}
            )
            home.write_units(IDENTITY, "ext4")
        self.assertEqual(
            flushed, [{".new"}, {".new", ".service"}, {".new", ".service", ".mount"}]
        )

    def test_the_wait_for_a_missing_disk_ends(self):
        home.write_units(IDENTITY, "ext4")
        wait = self.unit(f"{DEVICE}.d/homedisk.conf")
        self.assertRegex(wait["Unit"]["JobRunningTimeoutSec"], r"^[1-9]\d*s$")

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
        with unittest.mock.patch.object(home, "run", return_value="dev-new.device\n"):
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
        with unittest.mock.patch("os.chown") as chown:
            home.make_folders(BOX_ROOT, getpass.getuser())
        owners = {
            str(call.args[0].relative_to(home.MOUNT)): call.args[1]
            for call in chown.call_args_list
        }
        media = {f"shared/{kind}": BOX_ROOT for kind in home.KINDS}
        self.assertEqual(owners, {".": 0, "shared": 0, "backup": 0, **media})

    def test_nobody_but_root_opens_backup_or_writes_beside_the_media(self):
        home.MOUNT.chmod(0o777)
        with unittest.mock.patch("os.chown"):
            home.make_folders(BOX_ROOT, getpass.getuser())
        for name, mode in ((".", 0o755), ("shared", 0o755), ("backup", 0o700)):
            with self.subTest(name=name):
                self.assertEqual((home.MOUNT / name).stat().st_mode & 0o7777, mode)

    def test_an_access_list_of_an_old_disk_lets_nobody_in(self):
        someone, nobody, everything = os.getuid(), 0xFFFFFFFF, 7
        owner, user, group, mask, others = 1, 2, 4, 16, 32
        rules = struct.pack("<I", 2) + b"".join(
            struct.pack("<HHI", kind, rights, who)
            for kind, rights, who in (
                (owner, everything, nobody),
                (user, everything, someone),
                (group, 0, nobody),
                (mask, 0, nobody),
                (others, 0, nobody),
            )
        )
        films = home.MOUNT / "shared" / "films"
        films.mkdir(parents=True)
        for folder, name in (
            (home.MOUNT, "access"),
            (films, "access"),
            (home.MOUNT, "default"),
            (films, "default"),
        ):
            os.setxattr(folder, f"system.posix_acl_{name}", rules)
        with unittest.mock.patch("os.chown"):
            home.make_folders(BOX_ROOT, getpass.getuser())
        for folder in (home.MOUNT, *home.MOUNT.rglob("*")):
            with self.subTest(folder=folder.name):
                self.assertFalse(set(home.ACLS).intersection(os.listxattr(folder)))
        self.assertEqual(home.MOUNT.stat().st_mode & 0o7777, 0o710)

    def test_who_was_kept_out_of_an_old_disk_stays_out(self):
        admin = home.pwd.getpwnam(getpass.getuser()).pw_gid
        for before in (0o700, 0o750, 0o705, 0o701, 0o770):
            home.MOUNT.chmod(before)
            with self.subTest(before=oct(before)), unittest.mock.patch("os.chown") as chown:
                home.make_folders(BOX_ROOT, getpass.getuser())
                self.assertEqual(chown.call_args_list[0].args, (home.MOUNT, 0, admin))
                self.assertEqual(home.MOUNT.stat().st_mode & 0o7777, 0o710)


class PowerCutError(BaseException):
    pass


class FinishTest(HomeCase):
    def setUp(self):
        super().setUp()
        self.commands = []
        for place, name, stand_in in (
            (home, "write_units", unittest.mock.Mock()),
            (home, "refuse_fallback", unittest.mock.Mock()),
            (home, "run", self.commands.append),
            (type(home.MOUNT), "is_mount", lambda _path: True),
            (home.os, "chown", unittest.mock.Mock()),
        ):
            self.enterContext(unittest.mock.patch.object(place, name, stand_in))

    def finish(self):
        home.finish(IDENTITY, "ext4", BOX_ROOT, getpass.getuser())

    def enabled(self):
        return [line for line in self.commands if "enable" in line]

    def test_the_disk_opens_at_the_next_start_once_its_folders_are_there(self):
        self.finish()
        self.assertEqual(self.enabled(), [self.commands[-1]])

    def test_a_power_cut_before_the_folders_are_there_leaves_the_next_run_a_way(self):
        for step in ("refuse_folders", "make_folders"):
            with (
                self.subTest(step=step),
                unittest.mock.patch.object(home, step, side_effect=PowerCutError),
            ):
                self.assertRaises(PowerCutError, self.finish)
                self.assertEqual(self.enabled(), [])


class ReadyTest(HomeCase):
    def setUp(self):
        super().setUp()
        self.encrypted = {str(home.KEYS.parent), str(home.KEYS)}
        self.asked = []
        self.enterContext(unittest.mock.patch.object(home, "run", self.answer))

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

    def test_the_command_asks_for_an_encrypted_disk_before_it_changes_anything(self):
        change = unittest.mock.Mock()
        owner = unittest.mock.Mock(geteuid=lambda: 0, environ={"SUDO_USER": "owner"})
        with (
            unittest.mock.patch.object(tool, "os", owner),
            unittest.mock.patch.dict(tool.CHANGES, {"prepare": change, "adopt": change}),
            unittest.mock.patch.object(home, "box_root", return_value=0),
        ):
            for action in ("prepare", "adopt"):
                with self.subTest(action=action):
                    self.encrypted.clear()
                    self.assertRaisesRegex(RefusedError, "not encrypted", tool.command, ["box", "walle", action, "BIG"])
                    change.assert_not_called()
            self.encrypted.update({str(home.KEYS.parent), str(home.KEYS)})
            tool.command(["box", "walle", "prepare", "BIG"])
        change.assert_called_once()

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
            unittest.mock.patch.object(home, "write_units"),
            unittest.mock.patch.object(home, "start", side_effect=replay),
            unittest.mock.patch.object(home, "close") as close,
            unittest.mock.patch("os.chown") as chown,
        ):
            self.assertRaises(
                RefusedError, home.finish, IDENTITY, "ext4", BOX_ROOT, "admin"
            )
        close.assert_called_once()
        chown.assert_not_called()


if __name__ == "__main__":
    unittest.main()
