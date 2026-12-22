import configparser
import contextlib
import getpass
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from homedisk import home, prepare
from homedisk.host import RefusedError

from .disks import device

DEVICE = "dev-disk-by\\x2duuid-1234.device"
BOX_ROOT = 1000000


class HomeCase(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("MOUNT", "UNITS", "KEYS"):
            place = self.folder / name
            place.mkdir()
            self.enterContext(mock.patch.object(home, name, place))
        self.enterContext(mock.patch.object(home, "MAPPER", self.folder / "mapper"))
        self.output = self.enterContext(contextlib.redirect_stdout(io.StringIO()))


class UnitsTest(HomeCase):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(home, "attempt"))
        self.enterContext(mock.patch.object(home, "run", return_value=f"{DEVICE}\n"))

    def unit(self, name):
        parser = configparser.ConfigParser(interpolation=None, strict=True)
        parser.optionxform = str
        parser.read_string((home.UNITS / name).read_text(encoding="utf-8"))
        return parser

    def test_nothing_but_the_disk_itself_depends_on_the_home(self):
        home.write_units("1234", "ext4")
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
        home.write_units("1234", "ext4")
        wait = self.unit(f"{DEVICE}.d/homedisk.conf")
        self.assertEqual(wait["Unit"]["JobRunningTimeoutSec"], "30s")

    def test_the_units_name_the_key_the_disk_and_its_file_system(self):
        home.write_units("1234", "btrfs")
        start = self.unit("homedisk-unlock.service")["Service"]["ExecStart"].split()
        self.assertIn(str(home.key_of("1234")), start)
        self.assertIn("/dev/disk/by-uuid/1234", start)
        self.assertEqual(self.unit(home.MOUNT_UNIT)["Mount"]["Type"], "btrfs")

    def test_another_home_leaves_no_wait_for_the_old_disk(self):
        old = home.UNITS / "dev-old.device.d" / "homedisk.conf"
        old.parent.mkdir()
        old.touch()
        home.write_units("1234", "ext4")
        self.assertFalse(old.exists())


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
        with mock.patch("os.chown"):
            home.make_folders(BOX_ROOT, getpass.getuser())
        for name, mode in ((".", 0o755), ("shared", 0o755), ("backup", 0o700)):
            with self.subTest(name=name):
                self.assertEqual((home.MOUNT / name).stat().st_mode & 0o7777, mode)


class ReadyTest(HomeCase):
    def test_a_system_disk_that_is_not_encrypted_gets_no_key(self):
        for types, ready in (("crypt\npart\ndisk\n", True), ("part\ndisk\n", False)):
            with (
                self.subTest(types=types),
                mock.patch.object(home, "run", side_effect=["/dev/x\n", types]),
            ):
                if ready:
                    home.refuse_unready()
                else:
                    self.assertRaises(RefusedError, home.refuse_unready)

    def test_a_second_home_is_refused(self):
        home.MAPPER.touch()
        with mock.patch.object(home, "run", side_effect=["/dev/x\n", "crypt\n"]):
            self.assertRaises(RefusedError, home.refuse_unready)


class PrepareTest(HomeCase):
    def setUp(self):
        super().setUp()
        disk = device("sda", serial="BIG")
        self.enterContext(mock.patch.object(prepare, "choose", return_value=disk))
        self.erase = self.enterContext(mock.patch.object(prepare, "erase"))
        self.enterContext(mock.patch.object(prepare, "encrypt", return_value="1234"))
        self.finish = self.enterContext(mock.patch.object(home, "finish"))

    def prepare(self, *typed):
        with mock.patch("builtins.input", side_effect=typed):
            prepare.prepare("BIG", BOX_ROOT, "admin")

    def test_only_the_same_serial_typed_again_erases(self):
        for typed in ("", "yes", "big", "BIG BIG"):
            with self.subTest(typed=typed):
                self.assertRaises(RefusedError, self.prepare, typed)
        self.erase.assert_not_called()
        self.prepare("BIG", "")
        self.erase.assert_called_once()

    def test_a_disk_that_changed_while_the_owner_typed_is_not_erased(self):
        seen = [device("sda", serial="BIG"), device("sdb", serial="BIG")]
        with mock.patch.object(prepare, "choose", side_effect=seen):
            self.assertRaises(RefusedError, self.prepare, "BIG")
        self.erase.assert_not_called()

    def test_the_passphrase_is_shown_before_anything_else_can_fail(self):
        self.finish.side_effect = RefusedError("no mount")
        with mock.patch.object(prepare, "new_passphrase", return_value="aa-bb"):
            self.assertRaises(RefusedError, self.prepare, "BIG", "")
        self.assertIn("aa-bb", self.output.getvalue())


if __name__ == "__main__":
    unittest.main()
