import json
import sqlite3
import time
from unittest.mock import patch

from walle_selfcare import store as values
from walle_selfcare.pi import box, watch
from walle_selfcare.shell import CommandError, run

from .rig import Rig

POWER_OFF = "systemctl poweroff"


class NoDisk(Rig):
    def setUp(self):
        super().setUp()
        self.file = self.root / "var" / values.NAME

    def test_switches_off_and_tells_when_the_disk_takes_no_values(self):
        self.file.mkdir()
        told = [text for _ in range(3) for text in self.minute(85)]
        self.assertEqual(len(self.calls(POWER_OFF)), 1)
        self.assertEqual(len([text for text in told if "button" in text]), 1)
        self.assertTrue(self.sign())

    def full(self):
        """Returns:
            A change that lets the disk refuse every new row of values.
        """
        add = values.Store.add

        def refuse(store, row):
            if store.path == self.file:
                raise sqlite3.OperationalError("database or disk is full")
            add(store, row)

        return patch.object(values.Store, "add", refuse)

    def test_a_disk_that_fails_later_changes_nothing_he_does(self):
        self.minute(79)
        with self.full():
            told = [text for _ in range(5) for text in self.minute(79)]
            self.assertEqual(self.container("ollama"), "paused")
            self.assertEqual(len(told), 1)
        self.assertEqual(self.minute(79), [])
        self.minute(60)
        self.assertEqual(self.container("ollama"), "running")
        self.assertFalse((self.root / values.SPARE / values.NAME).exists())
        self.assertEqual(len(self.store().rows()), 8)

    def test_a_disk_that_comes_and_goes_brings_no_false_alarm(self):
        self.minute(50)
        with self.full():
            told = [text for _ in range(40) for text in self.minute(50)]
            self.assertTrue(self.sign())
        self.assertTrue(self.sign())
        self.assertEqual(len(self.messages()), len(told))
        self.file.rename(self.root / "away")
        (self.root / values.SPARE / values.NAME).unlink()
        self.file.mkdir()
        self.assertTrue(self.sign())
        self.assertEqual(len(self.messages()), len(told))

    def test_a_disk_he_cannot_even_read_forgets_nothing_once_it_is_back(self):
        self.minute(79)
        self.file.rename(self.root / "away")
        self.file.mkdir()
        self.minute(79)
        self.file.rmdir()
        (self.root / "away").rename(self.file)
        before = len(self.messages())
        self.minute(79)
        self.assertEqual(len(self.messages()), before)
        self.minute(60)
        self.assertEqual(self.container("ollama"), "running")

    def test_a_sign_never_takes_the_file_of_a_running_watcher(self):
        spare = self.root / values.SPARE / values.NAME
        with self.full():
            self.minute(79)
        self.assertTrue(self.sign())
        self.assertTrue(spare.exists())
        self.minute(79)
        self.file.rename(self.root / "away")
        self.file.mkdir()
        self.assertTrue(self.sign())
        self.assertFalse(spare.exists())

    def test_a_goodbye_because_of_heat_outlives_a_full_disk(self):
        self.now = int(time.time())
        with self.full():
            for _ in range(3):
                self.minute(85)
        self.write("jobs", "7 poweroff.target start waiting\n")
        self.assertEqual(self.finish("goodbye")[0], 0)
        self.assertEqual(self.store().goodbye("a" * 32)["cause"], "heat")

    def test_a_disk_that_comes_back_leaves_nothing_paused(self):
        self.file.mkdir()
        self.minute(79)
        self.assertEqual(self.container("ollama"), "paused")
        self.file.rmdir()
        self.minute(60)
        self.assertEqual(self.container("ollama"), "running")

    def test_a_damaged_index_is_set_aside_too(self):
        self.minute(50)
        add, hurt = values.Store.add, []

        def once(store, row):
            if not hurt:
                hurt.append(True)
                error = sqlite3.DatabaseError("database disk image is malformed")
                error.sqlite_errorcode = sqlite3.SQLITE_CORRUPT_INDEX
                raise error
            add(store, row)

        with patch.object(values.Store, "add", once):
            self.minute(50)
        self.assertTrue(self.file.with_suffix(".broken").exists())
        self.assertEqual(len(self.store().rows()), 1)


class SlowBox(Rig):
    def test_a_box_that_hangs_cannot_stop_the_shutdown(self):
        self.minute(79)
        self.minute(85)
        self.minute(85)
        self.write("hang/unpause", "")
        begin = time.monotonic()
        with patch.object(watch, "FAREWELL", 1):
            told = self.minute(85)
        self.assertLess(time.monotonic() - begin, 15)
        self.assertEqual(len(self.calls(POWER_OFF)), 1)
        self.assertIn("button", told[0])

    def test_a_box_that_hangs_cannot_stop_a_message(self):
        self.write("hang/exec", "")
        with patch.object(box, "WHOLE", 1):
            self.assertEqual(len(self.minute(71)), 1)


class Noise(Rig):
    def test_a_command_that_complains_without_end_is_ended(self):
        begin = time.monotonic()
        with self.assertRaises(CommandError) as caught:
            run(["bash", "-c", "yes complaint >&2"], 30, "")
        self.assertLess(time.monotonic() - begin, 20)
        self.assertLess(len(str(caught.exception)), 400)

    def test_a_complaint_is_kept_short_and_plain(self):
        with self.assertRaises(CommandError) as caught:
            run(
                ["bash", "-c", r"printf 'first\n\033[2Jno route\n' >&2; exit 3"],
                30,
                "",
            )
        self.assertTrue(str(caught.exception).endswith("[2Jno route"))
        self.assertTrue(str(caught.exception).isprintable())

    def test_much_text_on_both_ways_does_not_block(self):
        flood = "head -c 300000 /dev/zero | tr '\\0' x | tee /dev/stderr"
        self.assertEqual(len(run(["bash", "-c", flood], 30, "")), 300_000)

    def test_values_in_the_box_name_whether_he_acts(self):
        self.config["act"] = False
        self.minute(50)
        self.assertFalse(json.loads(self.read("run/walle/selfcare.json"))["acts"])
