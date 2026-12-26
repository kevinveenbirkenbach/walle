import dataclasses
import datetime
import hashlib
import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from scripts.household.backup.pi.walle_backup import (
    box,
    config,
    night,
    repo,
    run,
    second,
    trial,
    withdrawn,
)
from scripts.household.backup.pi.walle_backup.run import Failure

VALUES = {
    "box": "box",
    "project": "p",
    "folder": "/f",
    "agent_data": "/d",
    "database_container": "postgres",
    "keep_daily": 7,
    "keep_weekly": 4,
    "keep_monthly": 6,
    "second": "none",
    "second_port": 22,
    "news": "none",
    "news_server": "none",
    "news_to": "none",
}


def entry(name: str, moment: str, *tags: str) -> dict:
    return {"id": name, "time": moment, "tags": list(tags), "paths": ["/box"]}


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)


class ParseTest(unittest.TestCase):
    def test_copies_come_oldest_first_without_the_saved_lists(self):
        text = json.dumps(
            [
                entry("b", "2026-12-21T22:00:00.123456789Z", "good", "night"),
                entry("list", "2026-12-21T23:00:00Z", "withdrawn"),
                entry("a", "2026-12-20T22:00:00+01:00", "unchecked", "night"),
            ]
        )
        self.assertEqual([(copy.id, copy.good) for copy in repo.parse(text)], [("a", False), ("b", True)])

    def test_an_empty_place_has_no_copies(self):
        self.assertEqual(repo.parse("[]"), [])


class ShutOutTest(Folder):
    def look(self, copies: Path, **device: str) -> None:
        own = box.Box("box", "p")
        disks = {"root": {"type": "disk", "path": "/", "pool": "walle"}, "more": {"type": "disk", **device}}
        with unittest.mock.patch.object(own, "query", return_value={"expanded_devices": disks}):
            own.shut_out(copies)

    def test_a_box_that_reaches_the_copies_is_refused(self):
        copies = self.folder / "disk" / "backup"
        copies.mkdir(parents=True)
        way = self.folder / "way"
        way.symlink_to(copies)
        for source in (copies, copies.parent, copies / "data", way):
            with self.subTest(source=source), self.assertRaises(Failure):
                self.look(copies, source=str(source), path="/mnt")

    def test_other_disks_of_the_box_are_fine(self):
        copies = self.folder / "backup"
        self.look(copies, source=str(self.folder / "backup-of-others"), path="/mnt")
        self.look(copies, source="volume", pool="walle", path="/mnt")


class PickTest(unittest.TestCase):
    def setUp(self):
        self.copies = repo.parse(
            json.dumps(
                [
                    entry("early", "2026-12-20T02:00:00+00:00", "good", "night"),
                    entry("late", "2026-12-20T12:00:00+00:00", "good", "night"),
                    entry("saved", "2026-12-21T09:00:00+00:00", "good", "before-restore"),
                    entry("bad", "2026-12-21T12:00:00+00:00", "damaged", "night"),
                ]
            )
        )

    def test_a_day_gives_its_newest_good_night(self):
        self.assertEqual(trial.pick(self.copies, self.copies[1].day).id, "late")
        self.assertEqual(trial.pick(self.copies, "newest").id, "late")

    def test_a_saved_state_needs_its_time(self):
        self.assertEqual(trial.pick(self.copies, self.copies[2].name).id, "saved")
        with self.assertRaises(Failure):
            trial.pick(self.copies, self.copies[2].day)

    def test_a_damaged_copy_is_never_chosen(self):
        with self.assertRaises(Failure):
            trial.pick(self.copies, self.copies[3].name)


class ChangedTest(Folder):
    def put(self, part, content):
        name = hashlib.sha256(content).hexdigest()
        path = self.folder / part / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def test_one_changed_byte_is_found_in_every_part(self):
        (self.folder / "config").write_bytes(b"x")
        paths = [self.put(part, part.encode() * 1000) for part in ("data/ab", "index", "keys", "snapshots")]
        self.assertEqual(repo.changed(repo.stored(self.folder)), [])
        for path in paths:
            with self.subTest(path.parent.name):
                good = path.read_bytes()
                path.write_bytes(good[:500] + bytes([good[500] ^ 1]) + good[501:])
                self.assertEqual(repo.changed(repo.stored(self.folder)), [path])
                path.write_bytes(good)

    def test_a_missing_disk_is_an_error_and_not_an_empty_place(self):
        with self.assertRaises(Failure):
            repo.stored(self.folder)


class SpaceTest(Folder):
    def test_a_disk_without_room_stops_the_run(self):
        usage = unittest.mock.Mock(free=3 << 30)
        with unittest.mock.patch.object(night.shutil, "disk_usage", return_value=usage):
            night.need_space(self.folder, 20 << 30, first=False)
            with self.assertRaises(Failure):
                night.need_space(self.folder, 20 << 30, first=True)
            with self.assertRaises(Failure):
                night.need_space(self.folder, 40 << 30, first=False)

    def test_the_reserve_is_given_back_when_a_run_fails(self):
        with unittest.mock.patch.object(night, "RESERVE_BYTES", 4096):
            with night.reserve(self.folder):
                self.assertEqual((self.folder / night.RESERVE).stat().st_size, 4096)
            self.assertTrue((self.folder / night.RESERVE).exists())
            with self.assertRaises(Failure), night.reserve(self.folder):
                raise Failure("full")
            self.assertFalse((self.folder / night.RESERVE).exists())


class SettingsTest(Folder):
    def load(self, values):
        (self.folder / "config.json").write_text(json.dumps(values), encoding="utf-8")
        with unittest.mock.patch.object(config, "HOME", self.folder):
            return config.load()

    def test_every_missing_or_wrong_value_is_named(self):
        self.assertEqual(self.load(VALUES).keep_daily, 7)
        for name in VALUES:
            for values in ({key: value for key, value in VALUES.items() if key != name}, VALUES | {name: ""}):
                with self.subTest(name), self.assertRaises(Failure) as caught:
                    self.load(values)
                self.assertIn(name, str(caught.exception))

    def test_a_state_file_of_an_older_version_still_works(self):
        old = {"told": ["x"], "trial": {"at": "2026-12-01", "ok": False}, "newest": "2026-12-02"}
        with unittest.mock.patch.object(config, "STATE", self.folder / "state.json"):
            (self.folder / "state.json").write_text(json.dumps(old), encoding="utf-8")
            state = config.read_state()
        self.assertEqual((state["told"], state["newest"], state["trial"]["at"]), ({}, "2026-12-02", "2026-12-01"))
        self.assertEqual((state["trial"]["counts"], state["trial"]["ok"]), ({}, False))

    def test_notes_add_up(self):
        with unittest.mock.patch.object(config, "STATE", self.folder / "state.json"):
            self.assertEqual(config.read_state(), config.FIRST)
            config.note({"newest": "a", "cut": "b"})
            config.note({"cut": "c"})
            self.assertEqual(config.read_state(), config.FIRST | {"newest": "a", "cut": "c"})


class SingleTest(Folder):
    def test_a_second_run_stops_and_the_lock_is_free_afterwards(self):
        with unittest.mock.patch.object(run, "LOCK", self.folder / "lock"):
            with run.single(0), self.assertRaises(Failure), run.single(0):
                self.fail("two runs at once")
            with run.single(0):
                pass


class CallTest(unittest.TestCase):
    def test_endless_output_and_endless_time_are_stopped(self):
        for words, limits in ((("yes",), {}), (("sleep", "60"), {"timeout": 0.2})):
            with self.subTest(words), unittest.mock.patch.object(run, "MOST", 1 << 20), self.assertRaises(Failure):
                run.call(words, **limits)

    def test_input_and_folder_reach_the_command(self):
        self.assertEqual(run.call(["cat"], stdin=b"x" * 200_000), "x" * 200_000)
        self.assertEqual(run.call(["pwd"], cwd=Path("/usr")).strip(), "/usr")

    def test_a_reason_steers_no_terminal(self):
        with self.assertRaises(Failure) as caught:
            run.call(["sh", "-c", r"printf '\\033[2Jgr\303\274n\n' >&2; exit 3"])
        self.assertNotIn("\x1b", str(caught.exception))
        self.assertIn("grün", str(caught.exception))


class BoxFileTest(Folder):
    def read(self, path):
        own = box.Box("box", "p")
        with unittest.mock.patch.object(own, "root", return_value=self.folder):
            return own.read(path, 100)

    def test_a_file_is_read_and_a_missing_one_is_empty(self):
        (self.folder / "a").mkdir()
        (self.folder / "a/list").write_text("x", encoding="utf-8")
        self.assertEqual((self.read("/a/list"), self.read("/b/list")), ("x", ""))

    def test_a_link_is_never_followed(self):
        (self.folder / "etc").symlink_to("/etc")
        (self.folder / "list").symlink_to("/etc/passwd")
        for path in ("/etc/passwd", "/list"):
            with self.subTest(path), self.assertRaises(OSError):
                self.read(path)


class DeletionListTest(Folder):
    LINES = {"20260814T193207Z": "2026-10-01", "20260901T080000Z": "2026-11-01"}

    def setUp(self):
        super().setUp()
        self.kept, self.beside = self.folder / "kept.csv", self.folder / withdrawn.NAME
        self.noted = {}
        for name, value in (("KEPT", self.kept), ("note", self.noted.update)):
            patch = unittest.mock.patch.object(withdrawn, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_list_that_is_a_link_to_nowhere_is_not_taken_for_a_missing_one(self):
        path = self.folder / "list.csv"
        command = ["sh", "-c", withdrawn.READ, "sh", str(path), "9"]
        self.assertEqual(run.call(command), "")
        path.symlink_to("/no/such/place")
        with self.assertRaises(Failure):
            run.call(command)

    def test_the_list_only_grows(self):
        for lost in (None, self.kept, self.beside):
            if lost:
                lost.unlink()
            withdrawn.keep({} if lost else self.LINES, self.folder)
            self.assertEqual([withdrawn.known(place) for place in (self.kept, self.beside)], [self.LINES] * 2)

    def test_a_disk_that_is_away_is_never_made_up(self):
        withdrawn.keep(self.LINES, self.folder / "away")
        self.assertEqual(withdrawn.known(self.kept), self.LINES)
        self.assertFalse((self.folder / "away").exists())

    def test_only_a_grown_list_waits_for_the_second_place(self):
        withdrawn.keep(self.LINES, self.folder)
        self.assertEqual(self.noted, {"unsent": True})
        self.noted.clear()
        withdrawn.keep(self.LINES, self.folder)
        self.assertEqual(self.noted, {})

    def test_a_flood_of_deletions_from_the_box_is_told_and_an_endless_one_refused(self):
        more = {f"20260101T0000{number:02}Z": "2026-10-01" for number in range(withdrawn.MANY + 1)}
        for before in ({}, self.LINES):
            with self.subTest(before=len(before)):
                self.kept.unlink(missing_ok=True)
                self.beside.unlink(missing_ok=True)
                withdrawn.keep(before, self.folder)
                self.noted.clear()
                withdrawn.hear(more, self.folder)
                self.assertTrue(self.noted["many"])
                self.noted.clear()
                withdrawn.hear(more, self.folder)
                self.assertNotIn("many", self.noted)
        endless = {f"20260102T000{number:03}Z": "2026-10-01" for number in range(withdrawn.PEOPLE)}
        with self.assertRaises(Failure):
            withdrawn.keep(endless, self.folder)
        self.assertEqual(withdrawn.known(self.kept), self.LINES | more)

    def test_a_long_list_from_the_second_place_is_no_flood_and_its_new_lines_are_counted(self):
        more = {f"20260101T0000{number:02}Z": "2026-10-01" for number in range(withdrawn.MANY + 1)}
        withdrawn.keep(self.LINES, self.folder)
        away = dataclasses.replace(config.Config(**VALUES), second="u@s", folder=str(self.folder))
        copy = unittest.mock.Mock(good=True, id="1")
        place = unittest.mock.Mock(**{"months.return_value": ["2026-12"], "repo.return_value.copies.return_value": [copy]})
        place.repo.return_value.options = ()
        with (
            unittest.mock.patch.object(second, "Place", return_value=place),
            unittest.mock.patch.object(second, "Repo"),
            unittest.mock.patch.object(second, "read_list", return_value=self.LINES | more),
        ):
            said = second.fetch(away, "newest")
        self.assertIn(f"{len(more) + len(self.LINES)} people, {len(more)} came", said)
        self.assertNotIn("many", self.noted)

    def test_a_name_on_the_list_of_the_stopped_box_counts(self):
        withdrawn.keep(dict([next(iter(self.LINES.items()))]), self.folder)
        own = unittest.mock.Mock()
        own.read.return_value = withdrawn.write(self.LINES)
        place = unittest.mock.Mock(folder=str(self.folder), agent_data="/data")
        applied = withdrawn.entries_of(place)
        withdrawn.keep(self.LINES, self.folder)
        self.assertEqual(withdrawn.late(place, own, applied), 1)
        self.assertEqual(withdrawn.late(place, own, withdrawn.entries_of(place)), 0)
        self.assertEqual(withdrawn.known(self.kept), self.LINES)

    def test_one_bad_line_does_not_hide_the_good_ones(self):
        good, why = withdrawn.sift(withdrawn.write(self.LINES) + "a name\n")
        self.assertEqual((good, bool(why)), (self.LINES, True))
        self.assertEqual(withdrawn.sift(withdrawn.write(self.LINES)), (self.LINES, ""))

    def test_anything_but_two_dates_is_refused(self):
        for line in ("20260814T193207Z,2026-10-01,Name", "Name,2026-10-01", "20260814,2026-10-01"):
            with self.subTest(line), self.assertRaises(Failure):
                withdrawn.parse(f"{line}\n")


class SecondPlaceTest(unittest.TestCase):
    def test_a_new_month_starts_with_the_newest_good_copy(self):
        copies = repo.parse(
            json.dumps(
                [
                    entry("a", "2026-11-29T22:00:00+00:00", "good"),
                    entry("b", "2026-11-30T12:00:00+00:00", "good"),
                    entry("c", "2026-12-01T12:00:00+00:00", "damaged"),
                ]
            )
        )
        self.assertEqual(second.chosen(copies, "2026-12"), ["b"])
        self.assertEqual(second.chosen(copies, "2026-11"), ["a", "b"])
        self.assertEqual(second.chosen([], "2026-11"), [])

    def test_a_full_server_is_asked_first_and_its_own_words_are_the_reason(self):
        away = dataclasses.replace(config.Config(**VALUES), second="u@s")
        noted = {}
        with (
            unittest.mock.patch.object(second, "call", side_effect=Failure("ssh ended with status 1: FAIL: no room")) as call,
            unittest.mock.patch.object(second, "note", noted.update),
            unittest.mock.patch.object(second, "read_state", return_value=dict(config.FIRST)),
            self.assertRaises(Failure),
        ):
            second.send(away, 60)
        self.assertEqual(call.call_args.args[0][-1], "room")
        self.assertIn("no room", noted["second"]["why"])

    def test_a_missing_second_place_is_an_error_only_when_it_is_asked(self):
        alone = config.Config(**VALUES)
        second.send(alone, 60)
        with self.assertRaises(Failure):
            second.fetch(alone, "newest")

    def test_a_month_that_lost_or_changed_a_file_there_is_noted(self):
        def check(place, *_words):
            if "2026-11" in " ".join(place.options):
                raise Failure("pack is missing")

        away = dataclasses.replace(config.Config(**VALUES), second="u@s")
        noted, changed = {}, {"2026-10": ["data/ab/12"], "2026-11": [], "2026-12": []}
        with (
            unittest.mock.patch.object(second.Place, "months", return_value=list(changed)),
            unittest.mock.patch.object(second.Place, "damaged", side_effect=changed.get),
            unittest.mock.patch.object(repo.Repo, "restic", autospec=True, side_effect=check),
            unittest.mock.patch.object(second, "read_state", return_value=config.FIRST | {"unsearched": "then"}),
            unittest.mock.patch.object(second, "note", side_effect=noted.update),
        ):
            second.survey(away)
            self.assertEqual(noted, {"lost": ["2026-10", "2026-11"], "months": list(changed), "unsearched": ""})
            noted.clear()
            second.Place.months.side_effect = [["2026-11"], Failure("no route")]
            with self.assertRaises(Failure):
                second.survey(away)
        self.assertEqual(noted, {"unsearched": "then"})

    def test_a_month_that_vanished_is_lost_unless_seven_newer_ones_are_there(self):
        months = [f"2026-{number:02d}" for number in range(1, 10)]
        self.assertEqual(second.vanished(months, months[2:]), [])
        self.assertEqual(second.vanished(months[2:], months[3:]), ["2026-03"])
        self.assertEqual(second.vanished(months, []), months)

    def test_a_failure_keeps_the_time_of_the_last_success(self):
        state = {"second": {"reached": "then", "newest": "then", "damaged": [], "why": ""}}
        away = dataclasses.replace(config.Config(**VALUES), second="u@s")
        with (
            unittest.mock.patch.object(second, "read_state", return_value=state),
            unittest.mock.patch.object(second, "note", side_effect=state.update),
            unittest.mock.patch.object(second, "deliver", side_effect=Failure("away")),
            self.assertRaises(Failure),
        ):
            second.send(away, 60)
        self.assertEqual((state["second"]["reached"], state["second"]["why"]), ("then", "away"))


class WholeTest(unittest.TestCase):
    def test_a_copy_is_whole_only_when_restic_would_change_nothing(self):
        answers = {"\nno snapshots would be modified\n": True, "\nwould modify 1 snapshots": False}
        for answer, whole in answers.items():
            with self.subTest(answer), unittest.mock.patch.object(repo.Repo, "restic", return_value=answer):
                self.assertEqual(repo.Repo("/f").whole("a"), whole)


class ClockTest(unittest.TestCase):
    def test_tonight_is_not_yesterday(self):
        now = datetime.datetime(2026, 12, 21, 2, 0, tzinfo=datetime.UTC)
        for hours, enough in ((4, True), (6, False), (28, False)):
            stamp = (now - datetime.timedelta(hours=hours)).isoformat()
            place = unittest.mock.Mock()
            place.copies.return_value = repo.parse(json.dumps([entry("a", stamp, "good", "night")]))
            self.assertEqual(night.fresh_enough(place, now), enough)
