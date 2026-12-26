import gzip
import hashlib
import os
import signal
import sys
import tarfile
import unittest
import unittest.mock

from tests.agent._bench import NAMESPACE, SOURCE, BenchCase, contents, later

sys.path.insert(0, str(SOURCE))

import packs

NOISE = "".join(hashlib.sha256(bytes([number % 251, number // 251])).hexdigest() for number in range(3000))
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
        self.run_program("--apply")
        self.age(self.write(self.log, "second"), 20)
        self.run_program("--apply")
        self.age(self.write(self.log, "third"), 20)
        self.assert_failed(self.assert_kept(self.logs), "FAILED a.log.1", "already there")
        self.assertEqual([b"old lines", b"second", b"third"], self.unpacked(self.logs))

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
        self.replace("gzip", "rotates_log", log=self.log)
        self.assertIn("keep   a.log.1 (changed while it was packed)", self.run_program("--apply").out)
        self.assertEqual([b"new lines\n", b"old lines"], self.unpacked(self.logs))

    def test_a_young_log_that_moves_to_the_place_of_an_old_one_is_not_packed(self):
        young = self.age(self.write(self.logs / "young", "new lines"), 1)
        self.write(self.logs / "0.log.1", "first in line")
        self.age(self.logs / "0.log.1", 20)
        self.replace("gzip", "brings_young_log", other=young, log=self.log)
        self.assertIn("keep   a.log.1 (changed while it was listed)", self.run_program("--apply").out)
        self.assertEqual("new lines", self.log.read_text(encoding="utf-8"))

    def test_a_log_that_a_process_opens_while_it_is_packed_stays(self):
        self.replace("gzip", "opens_log", log=self.log)
        self.addCleanup(self.stop_holder)
        self.assertIn("keep   a.log.1 (changed while it was packed)", self.assert_kept(self.logs).out)

    def stop_holder(self):
        os.kill(int((self.root / "pid").read_text(encoding="utf-8")), signal.SIGKILL)

    def test_a_log_that_is_gone_when_its_turn_comes_is_no_failure(self):
        self.age(self.write(self.logs / "0.log.1", "first in line"), 20)
        self.replace("gzip", "takes_log_away", log=self.log)
        result = self.run_program("--apply")
        self.assertEqual(0, result.code, result.out + result.err)
        self.assertIn("keep   a.log.1", result.out)

    def test_a_file_that_takes_the_name_of_the_pack_meanwhile_is_never_replaced(self):
        for name in ("a.log.1.gz", "a.log.1.packed"):
            with self.subTest(name):
                self.fresh_bench()
                taken = self.logs / name
                self.replace("gzip", "takes_name", other=taken)
                self.assert_failed(self.assert_kept(self.log), "FAILED a.log.1")
                self.assertEqual("mine\n", taken.read_text(encoding="utf-8"))
                self.assertEqual({"a.log.1", name}, set(os.listdir(self.logs)))

    def test_a_log_that_a_run_had_taken_away_when_it_was_cut_off_comes_back(self):
        self.log.rename(self.logs / "a.log.1.packed")
        result = self.run_program("--apply")
        self.assertIn("back   a.log.1 (the run that packed it was cut off)", result.out)
        self.assertEqual(0, result.code, result.out + result.err)
        self.assertEqual(["a.log.1"], os.listdir(self.logs))
        self.run_program("--apply")
        self.assertEqual([b"old lines"], self.unpacked(self.logs))
        self.assertEqual(["a.log.1.gz"], os.listdir(self.logs))

    def test_a_log_with_two_names_after_a_run_that_was_cut_off_is_packed_once(self):
        os.link(self.log, self.logs / "a.log.1.packed")
        result = self.run_program("--apply")
        self.assertEqual(0, result.code, result.out + result.err)
        self.assertEqual(["a.log.1.gz"], os.listdir(self.logs))
        self.assertEqual([b"old lines"], self.unpacked(self.logs))

    def test_a_log_left_aside_never_replaces_a_newer_one_and_is_reported_at_once(self):
        self.log.rename(self.logs / "a.log.1.packed")
        self.age(self.write(self.log, "new lines"), 1)
        self.assert_failed(self.assert_kept(self.logs), "FAILED a.log.1 (not back in its place: File exists")

    def test_a_failed_gzip_keeps_the_log_and_leaves_no_half_pack(self):
        for part in ("writes_half", "is_killed"):
            with self.subTest(part):
                self.replace("gzip", part)
                self.assert_failed(self.assert_kept(self.logs), "FAILED a.log.1")

    def test_a_pack_that_cannot_be_read_back_is_not_done(self):
        self.replace("gzip", "cannot_be_read_back")
        self.assert_failed(self.assert_kept(self.logs), "FAILED a.log.1")

    def test_one_failed_log_does_not_stop_the_others(self):
        self.age(self.write(self.logs / "b.log.1", "other lines"), 20)
        self.replace("gzip", "fails_once")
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


class TestSwappedNames(PackCase):
    def setUp(self):
        super().setUp()
        self.foreign = self.age(self.write(self.root / "foreign" / "a.log.1", "foreign lines"), 20)

    def assert_foreign_untouched(self):
        self.assertEqual(["a.log.1"], os.listdir(self.foreign.parent))
        self.assertEqual("foreign lines", self.foreign.read_text(encoding="utf-8"))

    def test_a_link_in_the_place_of_the_pack_never_becomes_the_pack(self):
        partial = self.logs / "a.log.1.gz.partial"
        self.replace("gzip", "links_pack_elsewhere", other=partial, foreign=self.foreign)
        self.assert_failed(self.assert_kept(self.log), "FAILED a.log.1", "was replaced meanwhile")
        self.assertEqual(["a.log.1"], os.listdir(self.logs))
        self.assert_foreign_untouched()

    def test_a_pipe_in_the_place_of_the_pack_does_not_hold_the_run_up(self):
        partial = self.logs / "a.log.1.gz.partial"
        self.replace("gzip", "pipes_pack", other=partial)
        self.assert_failed(self.assert_kept(self.log), "FAILED a.log.1")
        self.assertEqual(["a.log.1"], os.listdir(self.logs))

    def test_a_pipe_in_the_place_of_the_log_does_not_hold_the_run_up(self):
        def swap(_tree):
            self.log.rename(self.logs / "moved")
            os.mkfifo(self.log)
            return False

        before = signal.signal(signal.SIGALRM, lambda *_: self.fail("the run waits for the pipe"))
        self.addCleanup(signal.signal, signal.SIGALRM, before)
        self.addCleanup(signal.alarm, 0)
        date = self.log.stat().st_mtime
        data = unittest.mock.patch.object(packs, "DATA_DIR", str(self.data))
        with data, unittest.mock.patch.object(packs, "in_use", swap), self.assertRaisesRegex(packs.Waits, "while it was listed"):
            signal.alarm(20)
            packs.pack_log("logs/a.log.1", date)
        self.assertEqual({"a.log.1", "moved"}, set(os.listdir(self.logs)))

    def test_a_link_in_the_place_of_the_folder_of_the_logs_is_not_followed(self):
        moved = self.data / "moved"
        self.replace("find", "moves_logs_after_listing", logs=self.logs, moved=moved, foreign=self.foreign)
        self.assert_failed(self.run_program("--apply"), "FAILED a.log.1")
        self.assertEqual(["a.log.1"], os.listdir(moved))
        self.assert_foreign_untouched()

    def test_a_folder_of_logs_that_moves_away_during_the_packing_takes_the_pack_along(self):
        moved = self.data / "moved"
        self.replace("gzip", "moves_logs_while_packing", logs=self.logs, moved=moved, foreign=self.foreign)
        self.run_program("--apply")
        self.assertEqual(["a.log.1.gz"], os.listdir(moved))
        self.assert_foreign_untouched()

    def test_a_link_in_the_place_of_the_archive_gets_nothing(self):
        self.log.unlink()
        self.session("old.json", "long ago")
        archive = self.data / "archive"
        self.replace("tar", "swaps_archive", other=archive, foreign=self.foreign)
        self.run_program("--apply")
        self.assertEqual([".gz"], [path.suffix for path in (self.data / "archive.moved").iterdir()])
        self.assert_foreign_untouched()

    def test_the_data_is_listed_read_and_packed_with_the_rights_of_its_owner(self):
        self.session("old.json", "long ago")
        self.assertEqual(0, self.run_program("--apply").code)
        rights = f"setpriv --reuid={os.getuid()} --regid={os.getgid()} --clear-groups timeout -k 10 7200 "
        asked = [line.removeprefix(rights).split()[0] for line in self.calls() if line.startswith(rights)]
        self.assertEqual({"find", "gzip", "tar"}, set(asked))
        others = [line for line in self.calls() if not line.startswith(rights)]
        self.assertEqual([], [line for line in others if {"find", "gzip", "tar"} & set(line.split())])


class TestSessions(PackCase):
    def test_a_failed_tar_leaves_no_archive_and_keeps_the_sessions(self):
        session = self.session("old.json", "long ago")
        for part in ("writes_half", "is_killed"):
            with self.subTest(part):
                self.replace("tar", part)
                self.assert_failed(self.assert_kept(session), "FAILED sessions")
                self.assertNotIn("exported", self.run_program("--apply").out)
                self.assertEqual([], self.archives())

    def test_an_archive_of_the_same_day_is_never_replaced(self):
        self.session("old.json", "long ago")
        self.run_program("--apply")
        before = contents(self.data / "archive")
        self.replace("tar", "writes_half")
        result = self.run_program("--apply")
        self.assertIn("already exported today", result.out)
        self.assertEqual(before, contents(self.data / "archive"))

    def test_a_half_archive_of_a_run_that_was_cut_off_goes_at_the_next_one(self):
        self.session("old.json", "long ago")
        self.replace("tar", "kills_run")
        run = f'echo $$ >{self.root / "run"}; exec "$@"'
        self.wrapper = ["bash", "-c", run, "run"]
        self.assertEqual(-9, self.run_program("--apply").code)
        self.assertEqual(1, len(self.archives()))
        (self.root / "bin" / "tar").unlink()
        self.now += 86400
        self.run_program("--apply")
        self.assertEqual([".gz"], [path.suffix for path in self.archives()])

    @unittest.skipUnless(os.getuid() == 0, "only root can give a file to another user")
    def test_the_archive_belongs_to_hermes(self):
        self.constants["ARCHIVE_OWNER"] = [12345, 12345]
        self.session("old.json", "long ago")
        self.run_program("--apply")
        found = [path.stat() for path in (self.data / "archive", *self.archives())]
        self.assertEqual(
            [(12345, 12345, 0o755), (12345, 12345, 0o644)], [(i.st_uid, i.st_gid, i.st_mode & 0o777) for i in found]
        )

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
    def test_no_log_is_lost_while_the_disk_is_full(self):
        self.age(self.write(self.log, NOISE), 20)
        result, after = self.on_full_disk(self.data, 100)
        self.assert_failed(result, "FAILED a.log.1", "No space left on device")
        self.assertEqual(["a.log.1"], os.listdir(after / "logs"))
        self.assertEqual(NOISE, (after / "logs" / "a.log.1").read_text(encoding="utf-8"))

    def test_no_half_archive_stays_while_the_disk_is_full(self):
        self.log.unlink()
        self.session("old.json", NOISE)
        result, after = self.on_full_disk(self.data, 100)
        self.assert_failed(result, "FAILED sessions")
        self.assertEqual([], os.listdir(after / "archive"))
        self.assertEqual(NOISE, (after / "sessions" / "old.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
