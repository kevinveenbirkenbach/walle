import mmap
import os
import shutil
import socket
import subprocess
import sys
import time
import unittest

from tests.agent.bench import NAMESPACE, SOURCE, BenchCase

sys.path.insert(0, str(SOURCE))

import entries

ODD_NAMES = ("a b", "a[b]c", "a*b", "a?b", "a\nb", "a|b", "back\\slash", "bad\udcff", " (deleted)")


class InUseCase(BenchCase):
    def hold(self, *command, **options):
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process

    def wait_for(self, path):
        for _ in range(200):
            if path.exists():
                return
            time.sleep(0.05)
        self.fail(f"{path} did not appear")


class TestOpenEntries(InUseCase):
    def test_an_open_file_stays_whatever_its_name_is(self):
        for name in ODD_NAMES:
            with self.subTest(name):
                self.setUp()
                path = self.work_in(self.tmp / name)
                with path.open("rb"):
                    result = self.assert_kept(path)
                self.assertIn("in use by a process", result.out)

    def test_a_folder_that_a_process_works_in_stays_whatever_its_name_is(self):
        for name in ODD_NAMES:
            with self.subTest(name):
                self.setUp()
                folder = self.work_in(self.tmp / name / "deep" / "file").parents[1]
                self.hold("sleep", "60", cwd=folder / "deep")
                self.assertIn("in use by a process", self.assert_kept(folder).out)

    def test_a_file_that_nobody_has_open_any_more_goes(self):
        path = self.work_in(self.tmp / "a[b]c")
        path.open("rb").close()
        self.run_program("--apply")
        self.assertFalse(path.exists())

    def test_a_program_that_runs_from_the_entry_stays(self):
        program = self.tmp / "tool" / "sleep"
        program.parent.mkdir()
        shutil.copy(self.real("sleep"), program)
        self.hold(str(program), "60")
        self.assertIn("in use by a process", self.assert_kept(program.parent).out)

    def test_a_file_that_is_only_mapped_into_memory_stays(self):
        path = self.write(self.tmp / "database", "x" * 5000)
        with path.open("rb") as file:
            view = mmap.mmap(file.fileno(), 0, prot=mmap.PROT_READ, trackfd=False)
        self.addCleanup(view.close)
        self.assertIn("in use by a process", self.assert_kept(path).out)

    def test_a_link_to_a_folder_in_use_stays(self):
        folder = self.work_in(self.root / "elsewhere" / "file").parent
        link = self.tmp / "link"
        link.symlink_to(folder)
        self.hold("sleep", "60", cwd=folder)
        self.assert_kept(link)

    def test_a_process_that_cannot_be_looked_at_keeps_every_entry(self):
        view = self.root / "bad"
        self.write(view / "1" / "fd", "not a folder")
        (view / "self").symlink_to("/proc/self")
        self.constants["PROC"] = str(view)
        self.assertIn("cannot be checked", self.assert_kept(self.work_in(self.tmp / "file")).out)


class TestSpecialEntries(BenchCase):
    def test_a_link_goes_and_the_folder_it_points_to_stays(self):
        folder = self.work_in(self.root / "elsewhere" / "file").parent
        (self.tmp / "link").symlink_to(folder)
        self.work_in(self.tmp / "folder" / "file")
        (self.tmp / "folder" / "link").symlink_to(folder)
        self.assert_kept(folder)
        self.assertEqual([], os.listdir(self.tmp))

    def test_a_socket_that_a_program_listens_on_stays(self):
        for name in ("socket", "folder/socket"):
            with self.subTest(name):
                path = self.tmp / name
                path.parent.mkdir(exist_ok=True)
                with socket.socket(socket.AF_UNIX) as server:
                    server.bind(str(path))
                    server.listen()
                    self.assertIn("is or holds a socket", self.assert_kept(path).out)

    def test_a_pipe_stays_while_it_is_open_and_goes_afterwards(self):
        path = self.tmp / "pipe"
        os.mkfifo(path)
        pipe = os.open(path, os.O_RDWR)
        self.assert_kept(path)
        os.close(pipe)
        self.run_program("--apply")
        self.assertFalse(path.exists())

    @unittest.skipUnless(os.getuid() == 0, "only root can give a file to another user")
    def test_a_folder_with_files_of_another_user_stays(self):
        folder = self.tmp / "shared"
        os.chown(self.work_in(folder / "theirs"), 12345, 12345)
        self.assertIn("holds files of another user", self.assert_kept(folder).out)


@unittest.skipUnless(NAMESPACE, "needs the right to mount a folder")
class TestMountedFolders(InUseCase):
    def bind(self, source, target):
        return ["bash", "-c", 'mount --bind "$1" "$2" && shift 2 && exec "$@"', "bind", source, target]

    def test_a_folder_that_is_mounted_inside_an_entry_stays(self):
        films = self.work_in(self.root / "films" / "film").parent
        for name in ("entry", "a b/point"):
            with self.subTest(name):
                point = self.tmp / name
                point.mkdir(parents=True)
                self.in_namespace(*self.bind(str(films), str(point)))
                self.assertIn("holds a mounted folder", self.assert_kept(films).out)
                self.assertTrue(point.exists())

    def test_an_entry_that_a_container_sees_in_another_place_stays(self):
        work = self.work_in(self.tmp / "work" / "file").parent
        (self.root / "point").mkdir()
        ready = self.root / "ready"
        self.hold(*NAMESPACE, *self.bind(str(work), str(self.root / "point")), "bash", "-c", f"touch {ready}; exec sleep 60")
        self.wait_for(ready)
        self.assertIn("is mounted in another place", self.assert_kept(work).out)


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
                self.setUp()
                entry = self.entry()
                self.during = change.format(entry)
                result = self.run_program("--apply")
                self.assertTrue((entry / "notes" / "old").exists(), result.out)
                self.assertIn("changed while it was checked", result.line("work"))

    def test_an_entry_that_vanishes_during_the_run_does_not_stop_it(self):
        self.entry()
        self.work_in(self.tmp / "x")
        self.work_in(self.tmp / "y")
        self.during = f"rm {self.tmp / 'x'}"
        result = self.run_program("--apply")
        self.assertEqual((0, []), (result.code, os.listdir(self.tmp)), result.out + result.err)
        self.assertEqual("2", result.record["deleted"])

    def test_a_file_that_changes_while_its_folder_is_deleted_stays(self):
        file = self.work_in(self.tmp / "folder" / "deep" / "file")
        tree = entries.look(str(self.tmp / "folder"))
        file.write_text("newer", encoding="utf-8")
        with self.assertRaises(entries.Halted):
            entries.remove(tree)
        self.assertEqual("newer", file.read_text(encoding="utf-8"))

    def test_a_file_that_arrives_while_its_folder_is_deleted_stays(self):
        self.work_in(self.tmp / "folder" / "old")
        tree = entries.look(str(self.tmp / "folder"))
        late = self.work_in(self.tmp / "folder" / "sub" / "late")
        with self.assertRaises(entries.Halted):
            entries.remove(tree)
        self.assertTrue(late.exists())

    def test_two_names_of_one_file_do_not_stop_the_deletion(self):
        first = self.work_in(self.tmp / "folder" / "first")
        os.link(first, self.tmp / "folder" / "second")
        result = self.run_program("--apply")
        self.assertEqual([], os.listdir(self.tmp), result.out)


if __name__ == "__main__":
    unittest.main()
