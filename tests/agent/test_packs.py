import gzip
import hashlib
import os
import tarfile
import unittest

from tests.agent.bench import HERE, NAMESPACE, BenchCase, contents, later

NOISE = "".join(hashlib.sha256(bytes([number % 251, number // 251])).hexdigest() for number in range(3000))
HALF = "head -c 100 /dev/zero; exit 1"
ODD_NAMES = ("a|b.log.1", "a\nb.log.1", "a b.log.1", "-c.log.1", "a[b]*?.log.1", "back\\slash.log.1", "bad\udcff.log.1")


class PackCase(BenchCase):
    def setUp(self):
        super().setUp()
        self.now = later(30, 3)
        self.logs = self.data / "logs"
        self.log = self.age(self.write(self.logs / "a.log.1", "old lines"), 20)

    def session(self, name, text):
        return self.age(self.write(self.data / "sessions" / name, text), 100)

    def archives(self):
        folder = self.data / "archive"
        return sorted(folder.iterdir()) if folder.exists() else []

    def unpacked(self, folder):
        found = []
        for path in folder.iterdir():
            packed = path.name.endswith(".gz")
            found.append(gzip.decompress(path.read_bytes()) if packed else path.read_bytes())
        return sorted(found)

    def assert_failed(self, result, *words):
        for word in words:
            self.assertIn(word, result.out)
        self.assertEqual((1, "ACTION_NEEDED=yes"), (result.code, result.last), result.out + result.err)
        self.assertEqual(("yes", "1"), (result.record["ACTION_NEEDED"], result.record["rc"]))


class TestLogs(PackCase):
    def test_an_older_pack_of_the_same_name_is_never_replaced(self):
        (self.logs / "a.log.1.gz").write_bytes(gzip.compress(b"much older lines"))
        self.assertEqual(0, self.run_program("--apply").code)
        self.assertEqual([b"much older lines", b"old lines"], self.unpacked(self.logs))

    def test_when_every_name_is_taken_the_log_stays(self):
        for days in (20, 20, 20):
            self.age(self.write(self.log, f"lines {days}"), days)
            result = self.assert_kept(self.log) if len(os.listdir(self.logs)) == 3 else self.run_program("--apply")
            self.write(self.log, "more lines")
        self.assert_failed(result, "FAILED a.log.1", "already there")

    def test_the_pack_keeps_date_and_rights_of_the_log(self):
        self.log.chmod(0o640)
        before = self.log.stat()
        self.run_program("--apply")
        after = (self.logs / "a.log.1.gz").stat()
        for fact in ("st_mode", "st_uid", "st_gid", "st_mtime_ns"):
            self.assertEqual(getattr(before, fact), getattr(after, fact), fact)

    def test_a_log_that_a_process_has_open_stays(self):
        with self.log.open("a", encoding="utf-8") as log:
            result = self.assert_kept(self.log)
            log.write("last lines")
        self.assertIn("keep   a.log.1 (in use by a process)", result.out)
        self.assertEqual(0, result.code)
        self.assertEqual("old lineslast lines", self.log.read_text(encoding="utf-8"))

    def test_a_log_that_is_rotated_while_it_is_packed_stays(self):
        rotate = f"mv {self.log} {self.log}.kept; echo 'new lines' >{self.log}"
        self.replace("gzip", f'{self.real("gzip")} "$@" && {{ [ "$1" = -t ] || {{ {rotate}; }} }}')
        self.assertIn("keep   a.log.1 (changed while it was packed)", self.run_program("--apply").out)
        self.assertEqual([b"new lines\n", b"old lines"], self.unpacked(self.logs))

    def test_a_young_log_that_moves_to_the_place_of_an_old_one_is_not_packed(self):
        young = self.age(self.write(self.logs / "young", "new lines"), 1)
        self.write(self.logs / "0.log.1", "first in line")
        self.age(self.logs / "0.log.1", 20)
        self.replace("gzip", f'[ -e {young} ] && mv {young} {self.log}\nexec {self.real("gzip")} "$@"')
        self.assertIn("keep   a.log.1 (changed while it was listed)", self.run_program("--apply").out)
        self.assertEqual("new lines", self.log.read_text(encoding="utf-8"))

    def test_a_failed_gzip_keeps_the_log_and_leaves_no_half_pack(self):
        for script in (HALF, "kill -9 $$"):
            with self.subTest(script):
                self.replace("gzip", script)
                self.assert_failed(self.assert_kept(self.logs), "FAILED a.log.1")

    def test_a_pack_that_cannot_be_read_back_is_not_done(self):
        self.replace("gzip", f'[ "$1" = -t ] && exec {self.real("gzip")} "$@"\necho half')
        self.assert_failed(self.assert_kept(self.logs), "FAILED a.log.1")

    def test_one_failed_log_does_not_stop_the_others(self):
        self.age(self.write(self.logs / "b.log.1", "other lines"), 20)
        self.replace("gzip", f'case "$*" in *a.log.1) exit 1 ;; esac\nexec {self.real("gzip")} "$@"')
        self.assert_failed(self.run_program("--apply"), "FAILED a.log.1")
        self.assertEqual({"a.log.1", "b.log.1.gz"}, set(os.listdir(self.logs)))

    def test_odd_log_names_are_packed_and_not_mixed_up(self):
        self.log.unlink()
        for name in ODD_NAMES:
            self.age(self.write(self.logs / name, f"lines of {ascii(name)}"), 20)
        result = self.run_program("--apply")
        self.assertEqual(0, result.code, result.out + result.err)
        for name in ODD_NAMES:
            text = gzip.decompress((self.logs / f"{name}.gz").read_bytes())
            self.assertEqual(f"lines of {ascii(name)}", text.decode())


class TestSessions(PackCase):
    def test_a_failed_tar_leaves_no_archive_and_keeps_the_sessions(self):
        session = self.session("old.json", "long ago")
        for script in (HALF, "kill -9 $$"):
            with self.subTest(script):
                self.replace("tar", script)
                self.assert_failed(self.assert_kept(session), "FAILED sessions")
                self.assertNotIn("exported", self.run_program("--apply").out)
                self.assertEqual([], self.archives())

    def test_an_archive_of_the_same_day_is_never_replaced(self):
        self.session("old.json", "long ago")
        self.run_program("--apply")
        before = contents(self.data / "archive")
        self.replace("tar", HALF)
        result = self.run_program("--apply")
        self.assertIn("already exported today", result.out)
        self.assertEqual(before, contents(self.data / "archive"))

    def test_a_folder_for_the_archive_that_cannot_be_made_is_reported(self):
        self.session("old.json", "long ago")
        self.write(self.data / "archive", "a file")
        self.assert_failed(self.assert_kept(self.data / "archive"), "archive is not a folder")

    def test_odd_session_names_are_exported_and_not_mixed_up(self):
        names = [name.replace(".log.1", ".json") for name in ODD_NAMES]
        for name in names:
            self.session(name, ascii(name))
        self.session("quoted\\n.json", "'quoted\\\\n.json'")
        result = self.run_program("--apply")
        self.assertEqual(0, result.code, result.out + result.err)
        (archive,) = self.archives()
        with tarfile.open(archive) as pack:
            found = {os.path.basename(row.name): pack.extractfile(row).read().decode() for row in pack.getmembers()}
        self.assertEqual({name: ascii(name) for name in [*names, "quoted\\n.json"]}, found)


@unittest.skipUnless(NAMESPACE, "needs the right to mount a small disk")
class TestFullDisk(PackCase):
    def on_full_disk(self, free):
        after = self.root / "after"
        self.in_namespace(str(HERE / "small_disk.sh"), str(self.data), str(after), str(free))
        return self.run_program("--apply"), after

    def test_no_log_is_lost_while_the_disk_is_full(self):
        self.age(self.write(self.log, NOISE), 20)
        result, after = self.on_full_disk(8192)
        self.assert_failed(result, "FAILED a.log.1", "No space left on device")
        self.assertEqual(["a.log.1"], os.listdir(after / "logs"))
        self.assertEqual(NOISE, (after / "logs" / "a.log.1").read_text(encoding="utf-8"))

    def test_no_half_archive_stays_while_the_disk_is_full(self):
        self.log.unlink()
        self.session("old.json", NOISE)
        result, after = self.on_full_disk(8192)
        self.assert_failed(result, "FAILED sessions")
        self.assertEqual([], os.listdir(after / "archive"))
        self.assertEqual(NOISE, (after / "sessions" / "old.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
