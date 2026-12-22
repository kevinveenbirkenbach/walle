import hashlib
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
UNLIMITED = 0
FILM_SIZE = 6_000_000


def checksums(folder):
    return {
        str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in folder.rglob("*")
        if path.is_file()
    }


@unittest.skipUnless(shutil.which("rsync"), "rsync is not installed")
class MediaCopyTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = root / "my videos"
        self.films = root / "disk" / "shared" / "films"
        self.programs = root / "bin"
        for folder in (self.source / "series one", self.films, self.programs):
            folder.mkdir(parents=True)
        shutil.copytree(ROOT / "scripts", root / "walle" / "scripts")
        shutil.copytree(ROOT / "make", root / "walle" / "make")
        shutil.copy(ROOT / "Makefile", root / "walle")
        shutil.copy(
            ROOT / "inventory/config.env.example", root / "walle" / "config.env"
        )
        self.script = root / "walle" / "scripts" / "pi" / "media-copy.sh"
        (self.source / "big film.mkv").write_bytes(os.urandom(FILM_SIZE))
        (self.source / "series one" / "a.mkv").write_bytes(os.urandom(1000))
        shutil.copy(HERE / "programs" / "ssh.sh", self.programs / "ssh")
        shutil.copy(HERE / "programs" / "rsync.sh", self.programs / "rsync")
        (self.programs / "sync").write_text('#!/bin/sh\nexit "$SYNC_STATUS"\n')
        for program in self.programs.iterdir():
            program.chmod(0o755)
        self.environment = {
            **os.environ,
            "HOME": str(root),
            "XDG_RUNTIME_DIR": str(root),
            "REAL_RSYNC": shutil.which("rsync"),
            "RSYNC_STATUS": "0",
            "COMPARE_STATUS": "0",
            "SYNC_STATUS": "0",
            "HOME_DISK_ROOT": str(root / "disk"),
            "HOME_DISK_MOUNTS": "/dev/mapper/homedisk /srv/homedisk",
            "PATH": f"{self.programs}:{os.environ['PATH']}",
        }

    def start(self, source, kind, speed):
        return self.run_as(["bash", str(self.script), str(source), kind], speed)

    def run_as(self, command, speed):
        return subprocess.Popen(
            command,
            env={**self.environment, "RSYNC_KBPS": str(speed)},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )

    def copy(self, source, kind):
        process = self.start(source, kind, UNLIMITED)
        output = process.communicate()[0].decode()
        return process.returncode, output

    def partial(self):
        (folder,) = self.films.glob(".media-copy-partial*")
        return folder / "big film.mkv"

    def test_every_file_arrives_with_its_checksum_and_readable_for_the_box(self):
        self.source.joinpath("big film.mkv").chmod(0o600)
        status, output = self.copy(self.source, "films")
        self.assertEqual(status, 0, output)
        self.assertEqual(checksums(self.films), checksums(self.source))
        self.assertTrue((self.films / "big film.mkv").stat().st_mode & 0o004)

    def test_a_stopped_copy_goes_on_and_ends_with_the_same_checksums(self):
        process = self.start(self.source, "films", 2000)
        deadline = time.monotonic() + 30
        while not any(self.films.glob(".big film.mkv.*")):
            self.assertLess(time.monotonic(), deadline, "the copy never started")
            time.sleep(0.05)
        time.sleep(1)
        os.killpg(process.pid, signal.SIGINT)
        process.communicate()
        self.assertNotEqual(process.returncode, 0)
        self.assertFalse((self.films / "big film.mkv").exists())
        self.assertGreater(self.partial().stat().st_size, 0)
        self.assertLess(self.partial().stat().st_size, FILM_SIZE)

        status, output = self.copy(self.source, "films")
        self.assertEqual(status, 0, output)
        self.assertEqual(checksums(self.films), checksums(self.source))

    def test_a_second_run_changes_nothing(self):
        self.copy(self.source, "films")
        before = {path: path.stat().st_ino for path in self.films.rglob("*")}
        status, output = self.copy(self.source, "films")
        self.assertEqual(status, 0, output)
        after = {path: path.stat().st_ino for path in self.films.rglob("*")}
        self.assertEqual(before, after)

    def test_a_file_with_other_content_is_kept_and_reported(self):
        (self.films / "big film.mkv").write_bytes(b"the older cut")
        status, _output = self.copy(self.source, "films")
        self.assertNotEqual(status, 0)
        self.assertEqual((self.films / "big film.mkv").read_bytes(), b"the older cut")

    def test_same_size_and_same_time_do_not_count_as_same_content(self):
        rotten = self.films / "big film.mkv"
        rotten.write_bytes(bytes(FILM_SIZE))
        shutil.copystat(self.source / "big film.mkv", rotten)
        self.assertNotEqual(self.copy(self.source, "films")[0], 0)
        self.assertEqual(rotten.read_bytes(), bytes(FILM_SIZE))

    def test_files_only_on_the_disk_stay(self):
        (self.films / "only here.mkv").write_bytes(b"keep me")
        status, output = self.copy(self.source, "films")
        self.assertEqual(status, 0, output)
        self.assertEqual((self.films / "only here.mkv").read_bytes(), b"keep me")

    def test_wrong_arguments_and_a_missing_disk_stop_before_any_copy(self):
        empty = self.source / "nowhere"
        for source, kind in (("", "films"), (empty, "films"), (self.source, "books")):
            with self.subTest(source=source, kind=kind):
                self.assertNotEqual(self.copy(source, kind)[0], 0)
        shutil.rmtree(self.films.parent)
        self.assertNotEqual(self.copy(self.source, "films")[0], 0)
        self.assertFalse(self.films.exists())

    def test_a_link_as_source_is_followed(self):
        link = self.source.parent / "Videos"
        link.symlink_to(self.source)
        status, output = self.copy(link, "films")
        self.assertEqual(status, 0, output)
        self.assertEqual(checksums(self.films), checksums(self.source))

    def test_a_link_on_the_disk_stops_the_copy(self):
        elsewhere = self.source.parent / "elsewhere"
        elsewhere.mkdir()
        (self.films / "series one").symlink_to(elsewhere)
        self.assertNotEqual(self.copy(self.source, "films")[0], 0)
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_unreadable_files_do_not_hide_a_file_with_other_content(self):
        (self.films / "big film.mkv").write_bytes(b"rotten")
        self.environment["RSYNC_STATUS"] = "23"
        status, output = self.copy(self.source, "films")
        self.assertNotEqual(status, 0)
        self.assertIn("big film.mkv", output)

    def test_a_mount_inside_the_library_stops_the_copy(self):
        home = "/dev/mapper/homedisk /srv/homedisk"
        for mounts in (
            f"{home}\\n/dev/vda2 /srv/homedisk/shared/films/Season",
            f"{home}\\n/dev/sdb1 /srv/homedisk",
            "/dev/sdb1 /srv/homedisk",
        ):
            with (
                self.subTest(mounts=mounts),
                mock.patch.dict(self.environment, {"HOME_DISK_MOUNTS": mounts}),
            ):
                self.assertNotEqual(self.copy(self.source, "films")[0], 0)
                self.assertEqual(checksums(self.films), {})

    def test_a_folder_whose_name_ends_with_a_new_line_is_copied_itself(self):
        for name in ("\n", "holidays\n\n"):
            with self.subTest(name=name):
                folder = self.source / name
                folder.mkdir()
                (folder / f"{len(name)}.mkv").write_bytes(b"film")
                status, output = self.copy(f"{self.source}/{name}", "films")
                self.assertEqual(status, 0, output)
                self.assertIn(f"{len(name)}.mkv", checksums(self.films))
                self.assertNotIn("big film.mkv", checksums(self.films))

    def test_a_folder_that_only_looks_like_ours_stays(self):
        for folder in (self.films, self.films / "series one"):
            old = folder / ".media-copy-partial"
            old.mkdir(parents=True)
            for name in ("big film.mkv", "a.mkv"):
                (old / name).write_bytes(b"the only copy")
        status, output = self.copy(self.source, "films")
        self.assertEqual(status, 0, output)
        kept = [path.read_bytes() for path in self.films.rglob(".media-*/*.mkv")]
        self.assertEqual(kept, [b"the only copy"] * 4)

    def test_a_folder_with_our_own_name_is_no_success(self):
        script = self.script.read_text(encoding="utf-8")
        name = re.search(r"^partial=(\S+)$", script, re.MULTILINE)[1]
        hidden = self.source / "Season 1" / name
        hidden.mkdir(parents=True, exist_ok=True)
        (hidden / "film.mkv").write_bytes(b"left out")
        self.assertNotEqual(self.copy(self.source, "films")[0], 0)

    def test_unreadable_files_are_no_success(self):
        for step in ("RSYNC_STATUS", "COMPARE_STATUS"):
            with (
                self.subTest(step=step),
                mock.patch.dict(self.environment, {step: "23"}),
            ):
                self.assertNotEqual(self.copy(self.source, "films")[0], 0)
                self.assertEqual(checksums(self.films), checksums(self.source))

    def test_the_pi_is_told_to_flush_every_film_to_the_disk(self):
        self.copy(self.source, "films")
        commands = (self.source.parent / "commands").read_text(encoding="utf-8")
        words = [line.split() for line in commands.splitlines()]
        programs = [line[0] for line in words]
        receiver = [number for number, line in enumerate(words) if "--server" in line]
        self.assertIn("--fsync", words[receiver[0]])
        self.assertIn("sync", programs[receiver[0] : receiver[1]])

    def test_a_disk_that_does_not_take_the_films_is_no_success(self):
        self.environment["SYNC_STATUS"] = "1"
        self.assertNotEqual(self.copy(self.source, "films")[0], 0)

    def test_make_runs_nothing_that_stands_in_a_folder_name(self):
        project = self.source.parent / "walle"
        for name in ("A$AP `touch ran`", "12\" $(shell touch ran) it's: new", "-n"):
            with self.subTest(name=name):
                (project / name).mkdir()
                (project / name / f"{len(name)}.mkv").write_bytes(b"film")
                command = ["make", "-C", str(project), "media-copy", "KIND=films"]
                process = self.run_as([*command, f"FROM={name}"], UNLIMITED)
                output = process.communicate()[0].decode()
                self.assertEqual(process.returncode, 0, output)
                self.assertTrue((self.films / f"{len(name)}.mkv").is_file())
                self.assertFalse((project / "ran").exists())

    def test_a_link_is_not_dropped_in_silence(self):
        (self.source / "linked.mkv").symlink_to("big film.mkv")
        self.assertNotEqual(self.copy(self.source, "films")[0], 0)


if __name__ == "__main__":
    unittest.main()
