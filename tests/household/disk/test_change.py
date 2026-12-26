import contextlib
import getpass
import subprocess
import unittest
import unittest.mock

from homedisk import adopt, attached, choose, contents, home, prepare
from homedisk.host import RefusedError

from ._disks import IDENTITY, HomeCase, device


class OpenedTest(HomeCase):
    def setUp(self):
        super().setUp()
        self.mapping = self.folder / "homedisk-look-sdb"
        for name, stand_in in (
            ("MAPPINGS", self.folder),
            ("lsblk", lambda _path: [{}]),
            ("close", unittest.mock.Mock()),
        ):
            self.enterContext(unittest.mock.patch.object(contents, name, stand_in))

    def open(self, status, appears):
        """
        Args:
            status: exit status of cryptsetup.
            appears: whether the opened disk is there afterwards.
        """

        def attempt(_command, _secret):
            if appears:
                self.mapping.touch()
            return subprocess.CompletedProcess([], status, b"", b"")

        with (
            unittest.mock.patch.object(contents, "attempt", attempt),
            contextlib.suppress(RefusedError),
            contents.opened("/dev/sdb", b"passphrase"),
        ):
            pass

    def test_whatever_this_run_opened_is_closed_again(self):
        stopped, wrong = 1, contents.WRONG_PASSPHRASE
        for status, appears in ((0, True), (stopped, True), (wrong, False)):
            with self.subTest(status=status, appears=appears):
                contents.close.reset_mock()
                self.mapping.unlink(missing_ok=True)
                self.open(status, appears)
                self.assertEqual(contents.close.called, appears)

    def test_what_somebody_else_opened_stays_open(self):
        self.mapping.touch()
        for status in (0, 5):
            with self.subTest(status=status):
                self.open(status, True)
                contents.close.assert_not_called()

    def test_a_group_that_lies_on_two_disks_is_not_started(self):
        for count, started in (("1", True), ("2", False)):
            run = unittest.mock.Mock(return_value=f"  {count} some-uuid data\n")
            with (
                self.subTest(count=count),
                unittest.mock.patch.object(contents, "run", run),
                contextlib.suppress(RefusedError),
                contents.lvm_opened("/dev/sdb"),
            ):
                pass
            programs = [call.args[0][0] for call in run.call_args_list]
            self.assertEqual("vgchange" in programs, started)

    def test_a_volume_with_a_snapshot_is_shown_and_not_its_parts(self):
        before = device("before")
        parts = device("real", children=[device("home"), before])
        changes = device("cow", children=[before])
        disk = device("sdb", children=[parts, changes, device("swap")])
        self.enterContext(
            unittest.mock.patch.object(contents, "run", return_value="1 some-uuid data")
        )
        with (
            unittest.mock.patch.object(contents, "lsblk", lambda _path: [disk]),
            contents.lvm_opened("/dev/sdb") as volumes,
        ):
            shown = [volume["name"] for volume in volumes]
        self.assertEqual(sorted(shown), ["before", "home", "swap"])

    def test_only_the_volumes_on_this_disk_are_stopped_the_upper_ones_first(self):
        pool = device("pool", children=[device("films")])
        lower = [device(name, children=[pool]) for name in ("meta", "data")]
        disk = device("sdb", children=lower)
        run = self.enterContext(unittest.mock.patch.object(contents, "run"))
        with unittest.mock.patch.object(contents, "lsblk", lambda _path: [disk]):
            contents.close_lvm("/dev/sdb")
        stopped = [call.args[0][-1] for call in run.call_args_list]
        self.assertEqual(stopped, ["films", "pool", "data", "meta"])

    def test_a_disk_that_was_replaced_is_not_even_looked_at(self):
        disk = self.plug(serial="OLD", label="Photos")
        self.enterContext(unittest.mock.patch.object(contents, "run", return_value="1\n"))
        with contents.frozen(disk):
            self.assertIn(disk["path"], self.open_files())
        self.listed["serial"] = "NEW"
        with self.assertRaises(RefusedError), contents.frozen(disk):
            self.fail("it was opened")


class HeldTest(HomeCase):
    def test_the_disk_stays_open_until_the_work_is_done(self):
        disk = self.plug()
        with attached.held(disk):
            self.assertIn(disk["path"], self.open_files())
        self.assertNotIn(disk["path"], self.open_files())

    def test_another_disk_since_the_list_was_made_is_refused_at_once(self):
        disk = self.plug()
        self.listed["serial"] = "NEW"
        with self.assertRaises(RefusedError), attached.held(disk):
            self.fail("it was held")

    def test_a_partition_counts_and_is_read_from_the_disk_itself(self):
        path = self.folder / "sda1"
        path.write_bytes(bytes(attached.EDGE))
        inner = device("sda1", type="part", path=str(path), size=attached.EDGE)
        disk = self.plug(children=[inner])
        with attached.held(disk) as refuse_changed:
            refuse_changed()
            read = {call.args[0][-1] for call in attached.run.call_args_list}
            self.assertEqual(read, {disk["path"], str(path)})
            path.write_bytes(b"another" + bytes(attached.EDGE - 7))
            self.assertRaises(RefusedError, refuse_changed)

    def test_an_unreadable_part_does_not_keep_a_disk_from_its_owner(self):
        disk = self.plug()
        broken = unittest.mock.MagicMock()
        broken.__enter__.return_value.read.side_effect = OSError(5, "broken")
        with (
            unittest.mock.patch("builtins.open", return_value=broken),
            attached.held(disk) as refuse_changed,
        ):
            refuse_changed()


class AdoptTest(HomeCase):
    def setUp(self):
        super().setUp()
        self.disk = self.plug(serial="OLD", fstype="crypto_LUKS", uuid=IDENTITY)
        self.choosing = unittest.mock.Mock(return_value=self.disk)
        self.disks = [self.disk]
        self.attempt = unittest.mock.Mock(return_value=self.ended(0))
        self.finish = unittest.mock.Mock()
        self.typed = unittest.mock.Mock(return_value="passphrase")
        for place, name, stand_in in (
            (choose, "choose", self.choosing),
            (adopt, "frozen", contextlib.nullcontext),
            (adopt, "refuse_unfit", unittest.mock.Mock(return_value="ext4")),
            (adopt, "attempt", self.attempt),
            (attached, "disks", lambda: self.disks),
            (getpass, "getpass", self.typed),
        ):
            self.enterContext(unittest.mock.patch.object(place, name, stand_in))

    def ended(self, status):
        return subprocess.CompletedProcess([], status, b"", b"no")

    def adopt(self):
        adopt.adopt("OLD", self.finish)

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
                unittest.mock.patch.object(home.os, moment, side_effect=OSError("cut off")),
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
        self.choosing = unittest.mock.Mock(return_value=self.disk)
        self.enterContext(unittest.mock.patch.object(choose, "choose", self.choosing))
        self.erasing = prepare.erase
        self.failing = None
        self.opens = False
        self.commands = []
        for name, stand_in in (
            ("erase", unittest.mock.Mock()),
            ("run", self.run_or_fail),
            ("new_passphrase", lambda: "aa-bb"),
        ):
            self.enterContext(unittest.mock.patch.object(prepare, name, stand_in))
        self.finish = unittest.mock.Mock()
        self.enterContext(unittest.mock.patch.object(prepare.termios, "tcflush"))
        self.enterContext(unittest.mock.patch.object(attached, "disks", lambda: [self.disk]))

    def run_or_fail(self, command, _secret=b""):
        self.commands.append(command)
        if "open" in command and self.opens:
            home.MAPPER.touch()
        if self.failing in command:
            raise RefusedError(f"{self.failing} failed")
        return ""

    def prepare(self, *typed):
        with unittest.mock.patch("builtins.input", side_effect=typed):
            prepare.prepare("BIG", self.finish)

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
                unittest.mock.patch("builtins.input", self.after(swap, "BIG")),
                self.assertRaises(RefusedError),
            ):
                prepare.prepare("BIG", self.finish)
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

    def test_the_owner_sees_how_the_case_is_switched_before_the_question(self):
        lines = ["USB case ASM1352R: mirror"]
        shown = []

        def look():
            shown.append(self.output.getvalue())

        with (
            unittest.mock.patch.object(prepare.hardware, "cases_of", return_value=lines),
            unittest.mock.patch("builtins.input", self.after(look, "no")),
        ):
            self.assertRaises(RefusedError, prepare.prepare, "BIG", self.finish)
        self.assertIn(lines[0], shown[0])
        prepare.erase.assert_not_called()

    def test_every_part_of_the_disk_is_erased(self):
        parts = [device(name, type="part") for name in ("sda1", "sda2")]
        self.erasing(device("sda", children=parts))
        wiped = [line[-1] for line in self.commands if line[0] == "wipefs"]
        self.assertEqual(wiped, ["/dev/sda1", "/dev/sda2", "/dev/sda"])

    def test_a_model_cannot_steer_the_terminal(self):
        prepare.show_loss(device("sda", model="\x1b[2JDisk"))
        self.assertNotIn("\x1b", self.output.getvalue())

    def test_a_home_somebody_else_opened_is_not_closed(self):
        home.MAPPER.touch()
        self.assertRaises(RefusedError, self.prepare, "BIG", "")
        self.assertNotIn("close", [word for line in self.commands for word in line])

    def test_a_home_that_opened_although_the_program_failed_is_closed(self):
        self.failing = "open"
        self.opens = True
        self.assertRaises(RefusedError, self.prepare, "BIG", "")
        self.assertIn("close", self.commands[-1])


if __name__ == "__main__":
    unittest.main()
