import datetime
import itertools
import os
import shutil
import time
import unittest
import unittest.mock
from pathlib import Path

from scripts.household.backup.pi.walle_backup import config, night, repo
from scripts.household.backup.pi.walle_backup.run import Failure
from tests.household.backup._bench import Bench, FakeRepo

SPOILED = Path("data/a")


def ago(**span):
    return datetime.datetime.now().astimezone() - datetime.timedelta(**span)


class NightTest(Bench):
    def setUp(self):
        super().setUp()
        self.repo = FakeRepo()
        self.files, self.wrong = {"a"}, itertools.repeat([])
        self.swap(night, "Repo", self.repo)
        self.swap(night, "stored", lambda _folder: set(self.files))
        self.swap(night, "changed", lambda _files: next(self.wrong))
        self.mend = self.swap(night, "mend", unittest.mock.Mock())

    def night(self):
        return night.attempt(self.config, repo.NIGHT, again=True)

    def later(self):
        return night.attempt(self.config, repo.NIGHT, again=False)

    def good(self):
        return [copy.good for copy in self.repo.copies()]

    def night_of(self, days):
        self.night()
        self.repo.redate(self.repo.copies()[-1].id, ago(days=days))

    def test_one_evening_makes_one_copy_by_itself_and_one_more_when_asked(self):
        self.night()
        self.later()
        self.assertEqual(len(self.repo.calls), 1)
        self.night()
        self.assertEqual((len(self.repo.calls), self.good()), (2, [True]))
        self.assertTrue(config.read_state()["night"]["ok"])

    def test_a_copy_that_does_not_come_back_right_never_counts(self):
        self.night_of(1)
        self.wrong = itertools.chain([[], [], ["b"]], itertools.repeat([]))
        with self.assertRaises(Failure):
            self.night()
        self.repo.torn = {f"copy{number}" for number in range(1, 9)}
        with self.assertRaises(Failure):
            self.night()
        self.assertEqual(self.good(), [True])
        self.assertFalse(config.read_state()["night"]["ok"])
        self.assertEqual(config.read_state()["newest"], self.repo.copies()[0].time.isoformat())

    def test_a_full_disk_leaves_the_good_copies(self):
        self.night_of(1)
        self.repo.dies = True
        with self.assertRaises(Failure):
            self.night()
        self.assertEqual(self.good(), [True])

    def test_what_a_killed_run_left_never_counts(self):
        self.night_of(1)
        self.repo.add("/box", (repo.NIGHT, repo.FRESH), afresh=False)
        self.assertEqual(self.good(), [True, False])
        self.night()
        self.assertEqual(self.good(), [True, True])

    def test_half_written_files_of_a_killed_run_go(self):
        half = self.place / "copies/data/ab/0f3c-tmp-123"
        half.parent.mkdir(parents=True)
        half.touch()
        whole = half.with_name("0f3c")
        whole.touch()
        config.note({"night": {"at": "", "ok": False, "why": "the run was cut off"}})
        self.night()
        self.assertEqual((half.exists(), whole.exists()), (False, True))

    def test_files_that_were_lost_in_the_second_place_are_looked_for_again(self):
        self.swap(night.second, "send", unittest.mock.Mock())
        survey = self.swap(night.second, "survey", unittest.mock.Mock())
        night.night(self.config, again=True)
        survey.assert_not_called()
        config.note({"lost": ["2026-11"]})
        night.night(self.config, again=True)
        survey.assert_called_once()

    def test_a_copy_that_lost_a_piece_is_marked_and_every_file_is_read_afresh_once(self):
        self.night_of(1)
        self.assertEqual(config.read_state()["worn"]["at"], "")
        self.wrong = itertools.chain([[SPOILED], [SPOILED]], itertools.repeat([]))
        self.repo.torn = {self.repo.copies()[0].id}
        self.night_of(0)
        self.assertEqual({**config.read_state()["worn"], "at": ""}, {"at": "", "files": 1, "copies": 1})
        self.assertEqual((self.good(), self.mend.call_count), ([False, True], 1))
        self.night()
        self.assertEqual(self.good(), [False, True])
        self.assertEqual((self.repo.calls, self.mend.call_count), ([False, True, False], 1))

    def test_one_wrong_read_of_a_good_file_changes_nothing(self):
        self.night_of(1)
        self.wrong = itertools.chain([[SPOILED]], itertools.repeat([]))
        self.night()
        self.assertEqual((self.good(), self.mend.called), ([True, True], False))

    def test_old_copies_go_and_the_newest_of_each_period_stays(self):
        for days in (300, 200, 170, 1):
            self.night_of(days)
        self.night()
        self.assertEqual(len(self.good()), 5)
        with unittest.mock.patch.object(night, "expired", side_effect=lambda copies, *_: copies[:-1]) as asked:
            self.night()
        self.assertEqual((asked.call_args.args[1], len(self.good())), ((7, 4, 6), 1))

    def test_a_copy_from_a_wrong_clock_stops_nothing_once_the_clock_is_right(self):
        self.night_of(-300)
        with unittest.mock.patch.object(night, "call", return_value="no\n"), self.assertRaises(Failure):
            self.night()
        with unittest.mock.patch.object(night, "call", return_value="yes\n"):
            self.later()
        self.assertEqual(len(self.repo.calls), 2)
        self.assertLessEqual(self.repo.copies()[-1].time, ago())

    def test_a_failed_copy_still_sends_what_is_good(self):
        self.repo.dies = True
        with unittest.mock.patch.object(night.second, "send") as send, self.assertRaises(Failure):
            night.night(self.config, again=True)
        send.assert_called_once()

    def test_a_search_of_the_second_place_that_broke_off_runs_again(self):
        self.swap(night.second, "send", unittest.mock.Mock())
        survey = self.swap(night.second, "survey", unittest.mock.Mock())
        config.note({"unsearched": ago(days=1).isoformat()})
        night.night(self.config, again=True)
        survey.assert_called_once()

    def test_a_damaged_list_of_deletions_stops_no_copy_and_is_named(self):
        beside = self.place / "copies" / night.withdrawn.NAME
        beside.write_bytes(b"20260814T193207Z,2026-10-01\n\xff\n")
        night.night(self.config, again=True)
        self.assertEqual(self.good(), [True])
        self.assertIn(str(beside), config.read_state()["deletions"]["why"])


class SalvageTest(Bench):
    def setUp(self):
        super().setUp()
        self.pack = self.place / "copies/data/ab/pack"
        self.pack.parent.mkdir(parents=True)
        self.pack.write_bytes(b"x" * 1000)
        self.repo = repo.Repo(self.config.folder)

    def salvage(self, free):
        broken = unittest.mock.patch.object(self.repo, "restic", side_effect=Failure("cannot read the pack"))
        with broken, unittest.mock.patch.object(repo.shutil, "disk_usage", return_value=unittest.mock.Mock(free=free)):
            repo.salvage(self.repo, [self.pack])

    def test_a_damaged_file_stays_while_room_or_time_is_too_short_to_save_it(self):
        with self.assertRaises(Failure):
            self.salvage(free=1500)
        self.repo.end = time.monotonic() - 1
        with self.assertRaises(Failure):
            self.salvage(free=1 << 30)
        self.assertTrue(self.pack.exists())
        self.assertFalse((self.place / "copies" / repo.SALVAGE).exists())

    def test_a_file_nobody_can_save_goes_so_that_the_night_can_go_on(self):
        self.salvage(free=1 << 30)
        self.assertFalse(self.pack.exists())


@unittest.skipUnless(shutil.which("restic"), "restic is not installed")
class DamageTest(Bench):
    def setUp(self):
        super().setUp()
        self.repo = repo.Repo(self.config.folder)
        self.repo.restic("init")
        self.put("big", os.urandom(2_000_000))
        self.night()

    def put(self, name, content):
        (self.box.root / name).write_bytes(content)

    def night(self):
        night.attempt(self.config, repo.NIGHT, again=True)

    def pack(self):
        packs = [path for path in repo.stored(self.place / "copies") if path.parts[-3] == "data"]
        return max(packs, key=lambda path: path.stat().st_size)

    def spoil(self, path):
        path.chmod(0o600)
        content = path.read_bytes()
        middle = len(content) // 2
        path.write_bytes(content[:middle] + bytes([content[middle] ^ 1]) + content[middle + 1 :])

    def test_a_lost_file_is_mended_from_the_box(self):
        self.pack().unlink()
        self.night()
        self.assertEqual([copy.good for copy in self.repo.copies()], [True])
        self.assertTrue(self.repo.sound())

    def test_what_nothing_can_mend_stays_marked_and_stops_no_later_night(self):
        self.repo.redate(self.repo.copies()[0].id, ago(days=1))
        self.put("small", b"small")
        (self.box.root / "big").unlink()
        self.spoil(self.pack())
        self.night()
        self.night()
        self.assertEqual([copy.good for copy in self.repo.copies()], [False, True])
        self.assertTrue(self.repo.sound())
        self.assertEqual(self.repo.restic("dump", self.repo.copies()[-1].id, str(self.box.root / "small")), "small")


if __name__ == "__main__":
    unittest.main()
