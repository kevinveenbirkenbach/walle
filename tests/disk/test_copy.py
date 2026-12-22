import hashlib
import os
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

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
        shutil.copy(ROOT / "config.env.example", root / "walle" / "config.env")
        self.script = root / "walle" / "scripts" / "pi" / "media-copy.sh"
        (self.source / "big film.mkv").write_bytes(os.urandom(FILM_SIZE))
        (self.source / "series one" / "a.mkv").write_bytes(os.urandom(1000))
        shutil.copy(HERE / "fake_ssh.sh", self.programs / "ssh")
        shutil.copy(HERE / "slow_rsync.sh", self.programs / "rsync")
        for program in self.programs.iterdir():
            program.chmod(0o755)
        self.environment = {
            **os.environ,
            "HOME": str(root),
            "XDG_RUNTIME_DIR": str(root),
            "REAL_RSYNC": shutil.which("rsync"),
            "HOME_DISK_ROOT": str(root / "disk"),
            "PATH": f"{self.programs}:{os.environ['PATH']}",
        }

    def start(self, source, kind, speed=UNLIMITED):
        return subprocess.Popen(
            ["bash", str(self.script), str(source), kind],
            env={**self.environment, "RSYNC_KBPS": str(speed)},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )

    def copy(self, source, kind="films"):
        process = self.start(source, kind)
        output = process.communicate()[0].decode()
        return process.returncode, output

    def partial(self):
        return self.films / ".media-copy-partial" / "big film.mkv"

    def test_every_file_arrives_with_its_checksum_and_readable_for_the_box(self):
        self.source.joinpath("big film.mkv").chmod(0o600)
        status, output = self.copy(self.source)
        self.assertEqual(status, 0, output)
        self.assertEqual(checksums(self.films), checksums(self.source))
        self.assertTrue((self.films / "big film.mkv").stat().st_mode & 0o004)

    def test_a_stopped_copy_goes_on_and_ends_with_the_same_checksums(self):
        process = self.start(self.source, "films", speed=2000)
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

        status, output = self.copy(self.source)
        self.assertEqual(status, 0, output)
        self.assertEqual(checksums(self.films), checksums(self.source))

    def test_a_second_run_changes_nothing(self):
        self.copy(self.source)
        before = {path: path.stat().st_ino for path in self.films.rglob("*")}
        status, output = self.copy(self.source)
        self.assertEqual(status, 0, output)
        after = {path: path.stat().st_ino for path in self.films.rglob("*")}
        self.assertEqual(before, after)

    def test_a_file_with_other_content_is_kept_and_reported(self):
        (self.films / "big film.mkv").write_bytes(b"the older cut")
        status, _output = self.copy(self.source)
        self.assertNotEqual(status, 0)
        self.assertEqual((self.films / "big film.mkv").read_bytes(), b"the older cut")

    def test_same_size_and_same_time_do_not_count_as_same_content(self):
        rotten = self.films / "big film.mkv"
        rotten.write_bytes(bytes(FILM_SIZE))
        shutil.copystat(self.source / "big film.mkv", rotten)
        self.assertNotEqual(self.copy(self.source)[0], 0)
        self.assertEqual(rotten.read_bytes(), bytes(FILM_SIZE))

    def test_files_only_on_the_disk_stay(self):
        (self.films / "only here.mkv").write_bytes(b"keep me")
        status, output = self.copy(self.source)
        self.assertEqual(status, 0, output)
        self.assertEqual((self.films / "only here.mkv").read_bytes(), b"keep me")

    def test_wrong_arguments_and_a_missing_disk_stop_before_any_copy(self):
        empty = self.source / "nowhere"
        for source, kind in (("", "films"), (empty, "films"), (self.source, "books")):
            with self.subTest(source=source, kind=kind):
                self.assertNotEqual(self.copy(source, kind)[0], 0)
        shutil.rmtree(self.films.parent)
        self.assertNotEqual(self.copy(self.source)[0], 0)
        self.assertFalse(self.films.exists())

    def test_a_link_is_not_dropped_in_silence(self):
        (self.source / "linked.mkv").symlink_to("big film.mkv")
        self.assertNotEqual(self.copy(self.source)[0], 0)


if __name__ == "__main__":
    unittest.main()
