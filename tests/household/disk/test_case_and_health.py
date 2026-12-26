import contextlib
import io
import os
import signal
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from homedisk import attached, contents, hardware, look
from homedisk.host import RefusedError, human, printable

from ._disks import device

TB = 1000**4


class CaseTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.block = self.root / "block"

    def plug_in(self, name, model, vendor):
        """
        Args:
            name: kernel name of the disk.
            model: model the disk or its case reports.
            vendor: False for a disk that hangs on no USB device.
        """
        usb = self.root / "devices" / "usb2" / "2-1"
        target = usb / "2-1:1.0" / "host6" / f"6:0:0:{name}"
        target.mkdir(parents=True)
        (target / "model").write_text(f"{model}\n")
        if vendor:
            (usb / "idVendor").write_text("174c\n")
        (self.block / name).mkdir(parents=True)
        (self.block / name / "device").symlink_to(target)

    def test_two_disks_of_one_case_are_found_as_one_case(self):
        self.plug_in("sda", "ASM1352R-PM", vendor=True)
        self.plug_in("sdb", "ASM1352R-PM", vendor=True)
        first = hardware.case_of("sda", self.block)
        self.assertEqual(first, hardware.case_of("sdb", self.block))
        self.assertEqual(first[1], "ASM1352R-PM")

    def test_other_disks_sit_in_no_case(self):
        self.plug_in("sdb", "ASM1352R-PM", vendor=False)
        self.assertIsNone(hardware.case_of("sdb", self.block))
        self.plug_in("sda", "Portable SSD", vendor=True)
        self.assertIsNone(hardware.case_of("sda", self.block))

    def test_the_mode_follows_from_what_the_bays_answer(self):
        cases = (
            ([TB, TB], [], hardware.SEPARATE),
            ([2 * TB], [TB, TB], hardware.JOINED),
            ([1.5 * TB], [TB, TB / 2], hardware.JOINED),
            ([TB], [TB, TB / 2], hardware.JOINED),
            ([2 * TB], [TB], hardware.JOINED),
            ([TB], [TB, TB], hardware.MIRROR),
            ([TB / 2], [TB, TB / 2], hardware.MIRROR),
            ([TB], [TB], hardware.SINGLE),
            ([TB], [], hardware.UNKNOWN),
        )
        for shown, bays, expected in cases:
            with self.subTest(shown=shown, bays=bays):
                self.assertEqual(hardware.mode(shown, bays), expected)

    def report(self, disks, bays):
        """
        Args:
            disks: what the case shows.
            bays: what smartctl answers for each query of a bay.

        Returns:
            The lines about the case.
        """
        with (
            unittest.mock.patch.object(
                hardware, "case_of", lambda _name, _block: ("usb", "case")
            ),
            unittest.mock.patch.object(hardware, "smart", lambda _p, _o, bay: bays[bay]),
        ):
            return hardware.cases_of(disks)

    def test_a_joined_case_names_the_disk_in_each_bay(self):
        bays = {
            f"usbasm1352r,{number}": {
                "user_capacity": {"bytes": TB},
                "serial_number": f"OWN{number}",
                "smart_status": {"passed": number == 0},
            }
            for number in (0, 1)
        }
        case, first, second = self.report([device("sda", size=2 * TB)], bays)
        self.assertIn(hardware.JOINED, case)
        self.assertIn("OWN0", first)
        self.assertIn("good", first)
        self.assertIn("OWN1", second)
        self.assertNotIn("good", second)

    def test_a_silent_case_with_two_disks_is_still_separate(self):
        bays = {"usbasm1352r,0": {}, "usbasm1352r,1": {}}
        (case,) = self.report([device("sda"), device("sdb")], bays)
        self.assertIn(hardware.SEPARATE, case)


class HealthTest(unittest.TestCase):
    def test_a_silent_disk_is_not_called_good(self):
        self.assertNotIn("good", hardware.verdict({}))

    def test_a_failing_disk_is_not_called_good(self):
        self.assertNotIn("good", hardware.verdict({"smart_status": {"passed": False}}))

    def test_broken_sectors_are_counted(self):
        rows = [
            {"id": 5, "raw": {"value": 71}},
            {"id": 9, "raw": {"value": 99999}},
            {"id": 197, "raw": {"value": 83}},
        ]
        answer = {
            "smart_status": {"passed": True},
            "power_on_time": {"hours": 4711},
            "ata_smart_attributes": {"table": rows},
        }
        phrase = hardware.verdict(answer)
        for number in ("4711", "71", "83"):
            self.assertIn(number, phrase)
        self.assertNotIn("99999", phrase)


class LookTest(unittest.TestCase):
    def test_a_disk_that_drops_off_does_not_hide_the_next_one(self):
        gone, next_one = device("sda", serial="GONE"), device("sdb", serial="NEXT")

        def is_claimed(path):
            if path == "/dev/sda":
                raise RefusedError("no such device")
            return True

        output = io.StringIO()
        with (
            unittest.mock.patch.object(attached, "disks", lambda: [gone, next_one]),
            unittest.mock.patch.object(attached, "is_claimed", is_claimed),
            unittest.mock.patch.object(hardware, "health_of", lambda _path: "good"),
            contextlib.redirect_stdout(output),
        ):
            look.look()
        self.assertIn("NEXT", output.getvalue())

    def test_what_a_disk_says_cannot_steer_the_terminal(self):
        output = io.StringIO()
        problem = RefusedError("hash \x1b]0;title\x07 is unknown")
        with (
            unittest.mock.patch.object(attached, "disks", lambda: [device("sda", serial="A")]),
            unittest.mock.patch.object(attached, "is_claimed", side_effect=problem),
            unittest.mock.patch.object(hardware, "health_of", lambda _path: "good \x1b[31m"),
            contextlib.redirect_stdout(output),
        ):
            look.look()
        self.assertIn("title", output.getvalue())
        self.assertNotIn("\x1b", output.getvalue())

    def test_an_error_after_ctrl_c_does_not_go_on_to_the_next_disk(self):
        before = signal.getsignal(signal.SIGINT)
        self.addCleanup(signal.signal, signal.SIGINT, before)

        def is_claimed(_path):
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            raise RefusedError("no such device")

        output = io.StringIO()
        both = [device("sda", serial="GONE"), device("sdb", serial="NEXT")]
        with (
            unittest.mock.patch.object(attached, "disks", lambda: both),
            unittest.mock.patch.object(attached, "is_claimed", is_claimed),
            unittest.mock.patch.object(hardware, "health_of", lambda _path: "good"),
            contextlib.redirect_stdout(output),
        ):
            self.assertRaises(KeyboardInterrupt, look.look)
        self.assertNotIn("NEXT", output.getvalue())


class OpeningTest(unittest.TestCase):
    def test_ctrl_c_while_a_disk_is_opened_closes_it_again(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        commands = []

        def attempt(command, _secret=b""):
            commands.append(command[:2])
            name = folder / command[-1]
            if command[1] == "open":
                name.touch()
                os.kill(os.getpid(), signal.SIGINT)
            else:
                name.unlink()
            return subprocess.CompletedProcess(command, 0, b"", b"")

        with (
            unittest.mock.patch.object(contents, "MAPPINGS", folder),
            unittest.mock.patch.object(contents, "attempt", attempt),
            unittest.mock.patch.object(contents, "lsblk", lambda path: [{"path": str(path)}]),
            self.assertRaises(KeyboardInterrupt),
            contents.opened("/dev/sda", b"secret"),
        ):
            self.fail("the disk was used although its owner wanted to stop")
        self.assertEqual(commands, [["cryptsetup", "open"], ["cryptsetup", "close"]])
        self.assertEqual(list(folder.iterdir()), [])


class TextTest(unittest.TestCase):
    def test_a_name_cannot_steer_the_terminal(self):
        name = printable("a\x1b[2Jb\nc\udcffd ä")
        self.assertTrue(name.isprintable())
        self.assertTrue(name.endswith("d ä"))

    def test_sizes_read_like_the_label_of_a_disk(self):
        for size, text in ((TB, "1.0 TB"), (931 * 10**9, "931.0 GB"), (0, "0 kB")):
            self.assertEqual(human(size), text)


if __name__ == "__main__":
    unittest.main()
