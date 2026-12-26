import errno
import functools
import os
import signal
import sys
import unittest
import unittest.mock
from pathlib import Path

from tests.agent._bench import NAMESPACE, SOURCE, BenchCase

sys.path.insert(0, str(SOURCE))

import cleanup
import entries


class TestChangesDuringTheRun(BenchCase):
    def entry(self):
        self.clone(self.tmp / "work" / "clone")
        return self.work_in(self.tmp / "work" / "notes" / "old").parents[1]

    def test_an_entry_that_changes_after_the_check_stays(self):
        changes = {
            "a new file": "echo late >{0}/notes/late",
            "more in a file": "echo late >>{0}/notes/old",
            "another file of the same name": "cp -p {0}/notes/old {0}/copy && mv {0}/copy {0}/notes/old",
        }
        for name, change in changes.items():
            with self.subTest(name):
                self.fresh_bench()
                entry = self.entry()
                self.during = change.format(entry)
                result = self.run_program("--apply")
                self.assertTrue((entry / "notes" / "old").exists(), result.out)
                self.assertIn("changed while it was checked", result.line("work"))

    def test_a_file_that_vanishes_during_the_check_keeps_the_entry(self):
        entry = self.entry()
        self.work_in(entry / "notes" / "gone")
        self.during = f"rm {entry}/notes/gone"
        self.assertIn("changed while it was checked", self.run_program("--apply").line("work"))
        self.assertTrue(entry.exists())

    def test_an_entry_that_a_process_starts_to_use_during_the_check_stays(self):
        entry = self.entry()
        pid = self.root / "pid"
        start = f"(cd {entry}/notes && exec env -i sleep 60) >/dev/null 2>&1 & echo $! >{pid}; sleep 0.1"
        self.during = f"{start}; ln -s /proc/$(cat {pid}) {self.root}/proc/$(cat {pid})"
        self.addCleanup(lambda: os.kill(int(pid.read_text(encoding="utf-8")), signal.SIGKILL))
        self.assertIn("changed while it was checked", self.assert_kept(entry).line("work"))

    def test_an_entry_that_vanishes_during_the_run_does_not_stop_it(self):
        self.entry()
        self.work_in(self.tmp / "x")
        self.work_in(self.tmp / "y")
        self.during = f"rm {self.tmp / 'x'}"
        result = self.run_program("--apply")
        self.assertEqual((0, []), (result.code, os.listdir(self.tmp)), result.out + result.err)
        self.assertEqual("2", result.record["deleted"])

    def removed_while(self, change):
        folder = self.work_in(self.tmp / "folder" / "deep" / "file").parents[1]
        self.work_in(folder / "other")
        tree = entries.look(str(folder))
        with self.assertRaises((entries.Kept, entries.Halted)) as caught:
            entries.remove(tree, change)
        self.assertEqual([folder], list(self.tmp.iterdir()))
        return str(caught.exception)

    def test_an_entry_that_is_needed_at_the_last_moment_is_back_in_its_place(self):
        before = {"file", "other"}
        self.assertEqual("needed", self.removed_while(lambda _: "needed"))
        self.assertEqual(before, {path.name for path in self.tmp.rglob("*") if path.is_file()})

    def test_an_entry_that_vanishes_at_the_last_moment_is_no_failure(self):
        path = self.work_in(self.tmp / "file")
        tree = entries.look(str(path))
        path.unlink()
        with self.assertRaisesRegex(entries.Kept, "vanished"):
            entries.remove(tree, lambda _: None)
        self.assertEqual([], os.listdir(self.tmp))

    def test_a_single_file_that_changes_at_the_last_moment_stays(self):
        path = self.work_in(self.tmp / "file")
        tree = entries.look(str(path))
        self.write(path, "newer")
        with self.assertRaisesRegex(entries.Kept, "changed while it was checked"):
            entries.delete(tree)
        self.assertEqual("newer", path.read_text(encoding="utf-8"))

    def test_a_file_comes_back_when_no_second_name_can_be_made(self):
        path = self.work_in(self.tmp / "file")
        full = OSError(errno.ENOSPC, "No space left on device")
        with unittest.mock.patch.object(os, "link", side_effect=full), self.assertRaisesRegex(entries.Kept, "needed"):
            entries.remove(entries.look(str(path)), lambda _: "needed")
        self.assertEqual([path], list(self.tmp.iterdir()))

    def test_a_file_that_changes_while_its_folder_is_deleted_stays(self):
        def change(tree):
            self.write(Path(tree.path) / "deep" / "file", "newer")

        self.assertIn("file changed meanwhile", self.removed_while(change))
        self.assertEqual("newer", (self.tmp / "folder" / "deep" / "file").read_text(encoding="utf-8"))

    def test_a_file_that_arrives_while_its_folder_is_deleted_stays(self):
        def change(tree):
            self.work_in(Path(tree.path) / "deep" / "late")

        self.assertIn("late changed meanwhile", self.removed_while(change))
        self.assertTrue((self.tmp / "folder" / "deep" / "late").exists())

    def someone_writes(self, path, _tree):
        self.write(path, "newer")
        return "needed"

    def test_a_new_entry_of_the_same_name_is_never_replaced(self):
        for name in ("file", "folder/file"):
            with self.subTest(name):
                self.fresh_bench()
                path = self.work_in(self.tmp / name)
                entry = self.tmp / name.partition("/")[0]
                needed = functools.partial(self.someone_writes, path)
                with self.assertRaises(OSError):
                    entries.remove(entries.look(str(entry)), needed)
                self.assertEqual("newer", path.read_text(encoding="utf-8"))
                self.assertEqual(["newer", "work"], sorted(self.texts()))
                self.assertIn("File exists", self.run_program("--apply").out)
                self.assertIn("work", self.texts())

    def test_a_new_empty_folder_is_not_replaced_either(self):
        self.work_in(self.tmp / ".walle-cleanup-x1" / "job" / "file")
        new = self.tmp / "job"
        new.mkdir()
        os.utime(new, (self.now, self.now))
        number = new.stat().st_ino
        self.assertIn("FAILED job (not back in its place: File exists", self.run_program("--apply").out)
        self.assertEqual(number, new.stat().st_ino)

    def texts(self):
        return [path.read_text(encoding="utf-8") for path in self.tmp.rglob("*") if path.is_file()]

    @unittest.skipUnless(NAMESPACE, "needs the right to mount a small disk")
    def test_a_full_disk_does_not_stop_the_deletion(self):
        self.work_in(self.clone(self.tmp / "work") / "new.txt")
        self.clone(self.tmp / "clean")
        self.work_in(self.tmp / "big" / "file")
        result, after = self.on_full_disk(self.tmp, 0)
        self.assertEqual((0, ["work"]), (result.code, os.listdir(after)), result.out + result.err)

    @unittest.skipUnless(NAMESPACE, "needs the right to mount a small disk")
    def test_an_entry_that_changes_on_a_full_disk_stays(self):
        entry = self.entry()
        self.during = f"echo more >>{entry}/notes/old"
        result, after = self.on_full_disk(self.tmp, 0)
        self.assertEqual(["work"], os.listdir(after), result.out)
        self.assertIn("changed while it was checked", result.line("work"))

    def test_an_entry_comes_back_when_a_run_was_cut_off(self):
        self.work_in(self.clone(self.tmp / ".walle-cleanup-x1" / "work") / "new.txt")
        dry = self.run_program()
        self.assertIn("work waits in", dry.out)
        self.assertEqual("ACTION_NEEDED=yes", dry.last)
        result = self.run_program("--apply")
        self.assertEqual((0, ["work"]), (result.code, os.listdir(self.tmp)), result.out + result.err)
        self.assertIn("back   work (the run that deleted it was cut off, so files of it may be gone)", result.out)
        self.assertTrue((self.tmp / "work" / "new.txt").exists())

    def test_an_entry_the_system_does_not_answer_for_stays_and_is_reported(self):
        for name in ("bad", "good"):
            self.work_in(self.tmp / name)
        ask = os.lstat

        def broken(path):
            if path == str(self.tmp / "bad"):
                raise OSError(errno.EIO, "Input/output error", path)
            return ask(path)

        report = cleanup.Report(self.now)
        with unittest.mock.patch.object(os, "lstat", broken):
            found = [name for name, _ in cleanup.own_entries(report, str(self.tmp), os.getuid())]
        self.assertEqual((["good"], 1), (found, report.failures))
        self.assertIn("bad cannot be checked: Input/output error", report.actions[0])

    def test_two_names_of_one_file_do_not_stop_the_deletion(self):
        first = self.work_in(self.tmp / "folder" / "first")
        os.link(first, self.tmp / "folder" / "second")
        result = self.run_program("--apply")
        self.assertEqual([], os.listdir(self.tmp), result.out)


if __name__ == "__main__":
    unittest.main()
