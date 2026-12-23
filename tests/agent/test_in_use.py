import functools
import mmap
import os
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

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
                self.fresh_bench()
                path = self.work_in(self.tmp / name)
                with path.open("rb"):
                    result = self.assert_kept(path)
                self.assertIn("in use by a process", result.out)

    def test_a_folder_that_a_process_works_in_stays_whatever_its_name_is(self):
        for name in ODD_NAMES:
            with self.subTest(name):
                self.fresh_bench()
                folder = self.work_in(self.tmp / name / "deep" / "file").parents[1]
                self.hold("sleep", "60", cwd=folder / "deep")
                self.assertIn("in use by a process", self.assert_kept(folder).out)

    def test_an_open_file_beside_it_with_a_longer_name_keeps_an_entry(self):
        work = self.work_in(self.tmp / "job")
        with self.write(self.root / "elsewhere", "log").open("rb"):
            self.assertFalse(self.run_program().line("job").startswith("   keep"))
        with self.write(self.tmp / "job.log", "log").open("rb"):
            self.assertIn("in use by a process", self.assert_kept(work).line("job"))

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

    def test_a_folder_that_only_a_thread_works_in_stays(self):
        folder = self.work_in(self.tmp / "folder" / "file").parent
        works = threading.Event()
        done = threading.Event()

        def work():
            os.unshare(os.CLONE_FS)
            os.chdir(folder)
            works.set()
            done.wait()

        thread = threading.Thread(target=work)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(done.set)
        self.assertTrue(works.wait(10))
        self.always_shown.append(str(os.getpid()))
        self.assertIn("in use by a process", self.assert_kept(folder).out)

    def test_a_script_that_a_program_has_read_and_closed_stays(self):
        script = self.write(self.tmp / "app" / "server.py", "import time; time.sleep(60)")
        python = self.tmp / "app" / "env" / "python"
        python.parent.mkdir()
        python.symlink_to(sys.executable)
        starts = {
            "whole name": ([sys.executable, str(script)], {}),
            "short name": ([sys.executable, "app/server.py"], {"cwd": self.tmp}),
            "through a link": ([sys.executable, str(self.root / "link" / "server.py")], {}),
            "own python": ([str(python), "-c", "import time; time.sleep(60)"], {}),
            "in an option": (["bash", "-c", "sleep 60; exit", f"--data={self.tmp / 'app'}"], {}),
            "in a setting through a link": (
                ["sleep", "60"],
                {"env": {"PATH": self.path, "X": str(self.root / "link")}},
            ),
            "in a setting": (["sleep", "60"], {"env": {"PATH": self.path, "PYTHONPATH": f"/a:{self.tmp / 'app'}"}}),
            "in a line": (["bash", "-c", f"while sleep 60; do cat <{script}; done"], {}),
            "after a letter": (["bash", "-c", "sleep 60; exit", f"-d{self.tmp / 'app'}"], {}),
            "in a longer setting": (["sleep", "60"], {"env": {"PATH": self.path, "X": f"--load {script}"}}),
        }
        (self.root / "link").symlink_to(self.tmp / "app")
        for name, (command, options) in starts.items():
            with self.subTest(name):
                process = self.hold(*command, **options)
                self.assertIn("in use by a process", self.assert_kept(self.tmp / "app").out)
                process.kill()
                process.wait()

    def test_an_entry_that_a_process_only_seems_to_name_goes(self):
        self.work_in(self.tmp / "app")
        self.hold("bash", "-c", "sleep 60; exit", str(self.tmp / "app2" / "server.py"))
        before = {"PATH": self.path, "OLDPWD": str(self.tmp / "app"), "USER": "app"}
        self.hold("sleep", "60", cwd=self.tmp, env=before)
        self.run_program("--apply")
        self.assertEqual([], os.listdir(self.tmp))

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
        work = self.work_in(self.tmp / "file")
        self.write(view / "1" / "stat", "1 (a b) c) S 0")
        result = self.assert_kept(work)
        self.assertIn("cannot be checked", result.line("file"))
        self.assertEqual((1, "ACTION_NEEDED=yes", "1"), (result.code, result.last, result.record["rc"]))
        self.write(view / "1" / "stat", "1 (a b) c) Z 0")
        self.assertEqual(0, self.run_program("--apply").code)
        self.assertFalse(work.exists())

    def test_a_file_that_only_a_thread_has_open_stays(self):
        path = self.work_in(self.tmp / "database")
        ready = self.root / "ready"
        code = (
            "import ctypes, sys, threading, time\n"
            "def hold():\n"
            "    file = open(sys.argv[1])\n"
            "    time.sleep(0.5)\n"
            "    open(sys.argv[2], 'w').close()\n"
            "    time.sleep(60)\n"
            "threading.Thread(target=hold).start()\n"
            "ctypes.CDLL(None).pthread_exit(None)\n"
        )
        process = self.hold(sys.executable, "-c", code, str(path), str(ready), cwd="/")
        self.wait_for(ready)
        self.assertIn(") Z ", Path(f"/proc/{process.pid}/stat").read_text(encoding="utf-8"))
        self.always_shown = [str(process.pid)]
        self.assertIn("in use by a process", self.assert_kept(path).out)

    def test_a_disk_image_that_is_mounted_stays(self):
        image = self.work_in(self.tmp / "disk.img")
        self.write(self.root / "loop0", f"{image}\n")
        self.constants["LOOPS"] = str(self.root / "loop*")
        self.assertIn("in use by a process", self.assert_kept(image).out)


class TestSpecialEntries(BenchCase):
    def listen(self, server, path):
        folder = os.open(path.parent, os.O_RDONLY)
        server.bind(f"/proc/self/fd/{folder}/{path.name}")
        server.listen()
        os.close(folder)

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
                    self.listen(server, path)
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
        self.hold(
            *NAMESPACE, *self.bind(str(work), str(self.root / "point")), "bash", "-c", f"touch {ready}; exec sleep 60"
        )
        self.wait_for(ready)
        self.assertIn("is mounted in another place", self.assert_kept(work).out)

    def test_a_folder_that_a_container_works_in_under_another_name_stays(self):
        work = self.work_in(self.tmp / "work" / "file").parent
        point, ready = self.root / "point", self.root / "ready"
        point.mkdir()
        inside = f"cd {point}/work && touch {ready} && exec sleep 60"
        self.hold(*NAMESPACE, *self.bind(str(self.tmp), str(point)), "bash", "-c", inside, cwd="/")
        self.wait_for(ready)
        self.assertIn("in use by a process", self.assert_kept(work).out)

    def test_an_entry_that_is_mounted_during_the_check_stays(self):
        work = self.clone(self.tmp / "work")
        point, ready, pid = self.root / "point", self.root / "ready", self.root / "pid"
        point.mkdir()
        hold = shlex.join(
            [*NAMESPACE, *self.bind(str(work), str(point)), "bash", "-c", f"touch {ready}; exec sleep 60"]
        )
        show = f"ln -s /proc/$(cat {pid}) {self.root}/proc/$(cat {pid})"
        wait = f"until [ -e {ready} ]; do sleep 0.02; done"
        self.during = f"cd /; env -i {hold} >/dev/null 2>&1 & echo $! >{pid}; {wait}; {show}"
        self.addCleanup(lambda: os.kill(int(pid.read_text(encoding="utf-8")), signal.SIGKILL))
        self.assertIn("is mounted in another place", self.assert_kept(work).line("work"))

    def test_an_entry_that_holds_a_mount_only_others_see_stays(self):
        entry = self.work_in(self.tmp / "work" / "file").parent
        parts = [entry / name for name in ("inner", "upper", "work", "merged")]
        for part in parts:
            part.mkdir()
        (self.root / "merged").mkdir()
        mounts = {
            "holds a mounted folder": f"mount -t tmpfs none {entry}/inner",
            "is a part of a mounted folder": "mount -t overlay none -o "
            f"lowerdir=/usr/share,upperdir={entry}/upper,workdir={entry}/work {self.root}/merged",
        }
        for number, (reason, mount) in enumerate(mounts.items()):
            with self.subTest(reason):
                ready = self.root / f"ready{number}"
                holder = self.hold(*NAMESPACE, "bash", "-c", f"{mount} && touch {ready} && exec sleep 60", cwd="/")
                self.wait_for(ready)
                self.assertIn(reason, self.assert_kept(entry).out)
                holder.kill()
                holder.wait()


class TestContainers(BenchCase):
    def test_a_container_that_ends_between_two_questions_is_no_failure(self):
        self.work_in(self.tmp / "old")
        script = (self.root / "bin" / "docker").read_text(encoding="utf-8").partition("\n")[2]
        first = f'if [ "$1" = inspect ] && mkdir {self.root}/ended 2>/dev/null; then exit 1; fi'
        self.containers(self.container("/elsewhere"))
        self.replace("docker", f"{first}\n{script}")
        result = self.run_program("--apply")
        self.assertEqual((0, []), (result.code, os.listdir(self.tmp)), result.out)
        self.assertTrue((self.root / "ended").exists())

    def container(self, *sources, **labels):
        return {"Mounts": [{"Source": str(source)} for source in sources], "Config": {"Labels": labels}}

    def test_an_entry_that_a_stopped_container_needs_stays(self):
        data = self.work_in(self.tmp / "data" / "base" / "file").parents[1]
        compose = "com.docker.compose.project."
        for name, found in {
            "whole entry": self.container("/elsewhere", data),
            "part of it": self.container(data / "base"),
            "started from it": self.container(**{f"{compose}working_dir": str(data)}),
            "second compose file": self.container(**{f"{compose}config_files": f"/a.yml,{data}/b.yml"}),
            "file with settings": self.container(**{f"{compose}environment_file": f"{data}/job.env"}),
        }.items():
            with self.subTest(name):
                self.containers(self.container(), found)
                self.assertIn("a container uses it", self.assert_kept(data).line("data"))

    def test_an_entry_that_is_the_place_of_a_volume_stays(self):
        data = self.work_in(self.tmp / "data" / "file").parent
        self.volumes({"Options": None}, {"Options": {"type": "none", "o": "bind", "device": str(data)}})
        self.assertIn("a container uses it", self.assert_kept(data).line("data"))

    def test_other_entries_go_while_containers_run(self):
        self.work_in(self.tmp / "old")
        self.volumes({"Options": {"type": "tmpfs"}})
        self.containers(self.container("/elsewhere"), {"Mounts": [], "Config": {"Labels": None}})
        self.run_program("--apply")
        self.assertEqual([], os.listdir(self.tmp))

    def test_nothing_goes_when_docker_does_not_tell_what_containers_use(self):
        work = self.work_in(self.tmp / "work")
        for name, text in (
            ("names", None),
            ("containers", "[{}]"),
            ("containers", "no json"),
            ("volume_names", None),
            ("volumes", "[{}]"),
        ):
            with self.subTest(f"{name} {text}"):
                self.containers(self.container())
                self.volumes({"Options": None})
                path = self.root / "docker" / name
                path.unlink() if text is None else self.write(path, text)
                self.assertIn("docker does not say", self.assert_kept(work).line("work"))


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
        self.assertEqual("needed", self.removed_while(lambda tree: "needed"))
        self.assertEqual(before, {path.name for path in self.tmp.rglob("*") if path.is_file()})

    def test_an_entry_that_vanishes_at_the_last_moment_is_no_failure(self):
        path = self.work_in(self.tmp / "file")
        tree = entries.look(str(path))
        path.unlink()
        with self.assertRaisesRegex(entries.Kept, "vanished"):
            entries.remove(tree, lambda tree: None)
        self.assertEqual([], os.listdir(self.tmp))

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

    def test_a_full_disk_does_not_stop_the_deletion(self):
        self.work_in(self.clone(self.tmp / "work") / "new.txt")
        self.clone(self.tmp / "clean")
        self.work_in(self.tmp / "big" / "file")
        result, after = self.on_full_disk(self.tmp, 0)
        self.assertEqual((0, ["work"]), (result.code, os.listdir(after)), result.out + result.err)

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
        self.assertIn("back   work", result.out)
        self.assertTrue((self.tmp / "work" / "new.txt").exists())

    def test_two_names_of_one_file_do_not_stop_the_deletion(self):
        first = self.work_in(self.tmp / "folder" / "first")
        os.link(first, self.tmp / "folder" / "second")
        result = self.run_program("--apply")
        self.assertEqual([], os.listdir(self.tmp), result.out)


if __name__ == "__main__":
    unittest.main()
