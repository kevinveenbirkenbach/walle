import hashlib
import mmap
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HOME = ("/dev/mapper/homedisk", "/srv/homedisk")
UNLIMITED = 0
FILM_SIZE = 6_000_000


def checksums(folder):
    return {
        str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in folder.rglob("*")
        if path.is_file()
    }


def drops_pages(folder):
    """
    Args:
        folder: a folder of the file system to ask.

    Returns:
        True when a file there leaves the memory once the kernel is told to drop it.
    """
    with tempfile.NamedTemporaryFile(dir=folder) as probe:
        probe.write(bytes(1 << 16))
        probe.flush()
        os.fsync(probe.fileno())
        os.posix_fadvise(probe.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        asked = ["fincore", "--noheadings", "--raw", "--output", "PAGES", probe.name]
        return subprocess.run(asked, capture_output=True, text=True, check=True).stdout.strip() == "0"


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
        shutil.copy(HERE / "programs" / "fincore.sh", self.programs / "fincore")
        shutil.copy(HERE / "programs" / "sync.sh", self.programs / "sync")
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
            "HELD": "",
            "HOME_DISK_ROOT": str(root / "disk"),
            "HOME_DISK_MOUNTS": str(root / "mounts"),
            "PATH": f"{self.programs}:{os.environ['PATH']}",
        }

        self.mounts(HOME)

    def mounts(self, *places):
        """
        Args:
            places: device and folder of each mount of the Pi but its system
                disk, in the order they were mounted.
        """
        lines = ["20 1 8:2 / / rw - ext4 /dev/vda2 rw"]
        for number, (device, place) in enumerate(places, start=21):
            above = 20 if number == 21 else 21
            lines.append(f"{number} {above} 8:{number} / {place} rw - ext4 {device} rw")
        table = Path(self.environment["HOME_DISK_MOUNTS"])
        table.write_text("\n".join(lines) + "\n", encoding="utf-8")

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
        there = self.partial().stat().st_size
        self.assertLess(there, FILM_SIZE)

        status, output = self.copy(self.source, "films")
        self.assertEqual(status, 0, output)
        sent = int(re.search(r"Literal data: ([\d,]+)", output)[1].replace(",", ""))
        self.assertLess(sent, FILM_SIZE - there / 2)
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
        self.mounts()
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
        for places in (
            (HOME, ("/dev/vda2", "/srv/homedisk/shared/films/Season")),
            (HOME, ("/dev/mapper/homedisk", "/srv/homedisk/shared/films")),
            (HOME, ("/dev/sdb1", "/srv/homedisk")),
            (("/dev/sdb1", "/srv/homedisk"),),
            (),
        ):
            with self.subTest(places=places):
                self.mounts(*places)
                self.assertNotEqual(self.copy(self.source, "films")[0], 0)
                self.assertEqual(checksums(self.films), {})

    def test_two_copies_at_the_same_time_never_replace_a_film(self):
        other = self.source.parent / "other videos"
        other.mkdir()
        (other / "big film.mkv").write_bytes(b"another film")
        first = self.start(self.source, "films", 800)
        deadline = time.monotonic() + 30
        while not any(self.films.glob(".big film.mkv.*")):
            self.assertLess(time.monotonic(), deadline, "the copy never started")
            time.sleep(0.05)
        self.assertNotEqual(self.copy(other, "films")[0], 0)
        self.assertFalse((self.films / "big film.mkv").exists())
        output = first.communicate()[0].decode()
        self.assertEqual(first.returncode, 0, output)
        self.assertNotEqual(self.copy(other, "films")[0], 0)
        self.assertEqual(checksums(self.films), checksums(self.source))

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
        self.copy(self.source, "films")
        words = (self.source.parent / "commands").read_text(encoding="utf-8").split()
        name = words[words.index("--partial-dir") + 1]
        hidden = self.source / "Season 1" / name
        hidden.mkdir(parents=True, exist_ok=True)
        (hidden / "film.mkv").write_bytes(b"left out")
        self.assertNotEqual(self.copy(self.source, "films")[0], 0)

    def test_unreadable_files_are_no_success(self):
        for step in ("RSYNC_STATUS", "COMPARE_STATUS"):
            with (
                self.subTest(step=step),
                unittest.mock.patch.dict(self.environment, {step: "23"}),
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
        between = programs[receiver[0] : receiver[1]]
        self.assertIn("sync", between)
        forget = next(n for n, line in enumerate(words) if "iflag=nocache" in line)
        self.assertLess(receiver[0] + between.index("sync"), forget)
        self.assertLess(forget, receiver[1])

    def test_a_film_that_stays_in_the_memory_of_the_pi_is_no_success(self):
        for name in ("big film.mkv", "a.mkv"):
            with self.subTest(name), unittest.mock.patch.dict(self.environment, {"HELD": name}):
                status, output = self.copy(self.source, "films")
                self.assertNotEqual(status, 0, output)
                self.assertNotIn("OK:", output)
                self.assertIn(name.replace(" ", "\\ "), output)
                self.assertIn("chown -h", output)

    @unittest.skipUnless(shutil.which("fincore"), "fincore is not installed")
    def test_pages_another_program_holds_are_seen_by_the_real_fincore(self):
        if not drops_pages(self.films.parent):
            self.skipTest("the temporary folder keeps every page in memory, as tmpfs does")
        (self.programs / "fincore").unlink()
        self.assertEqual(self.copy(self.source, "films")[0], 0)
        with (self.films / "big film.mkv").open("rb") as film, mmap.mmap(film.fileno(), 0, prot=mmap.PROT_READ) as held:
            self.assertEqual(len(held[:]), FILM_SIZE)
            status, output = self.copy(self.source, "films")
        self.assertNotEqual(status, 0, output)
        self.assertNotIn("OK:", output)

    def test_a_film_only_on_the_disk_may_stay_in_memory(self):
        (self.films / "only here.mkv").write_bytes(b"somebody watches this")
        with unittest.mock.patch.dict(self.environment, {"HELD": "only here.mkv"}):
            status, output = self.copy(self.source, "films")
        self.assertEqual(status, 0, output)

    @unittest.skipIf(os.geteuid() == 0, "root can read every file")
    def test_an_unreadable_file_that_only_the_disk_holds_is_no_obstacle(self):
        sealed = self.films / "sealed.mkv"
        sealed.write_bytes(b"left by somebody else")
        sealed.chmod(0)
        status, output = self.copy(self.source, "films")
        self.assertEqual(status, 0, output)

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
