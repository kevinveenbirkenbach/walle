import contextlib
import fcntl
import io
import json
import shutil
from unittest import mock

from walle_grow.git import Unanswered
from walle_guard import __main__ as program
from walle_guard.box import Box, BoxError
from walle_guard.control import ControlError, show, turn_off, turn_on
from walle_guard.program import HOMES, PAGES
from walle_guard.store import Store
from walle_guard.trial import Trial
from walle_guard.words import in_him, in_reach

from tests.pi.grow._town import git
from tests.pi.grow.guard._house import BROKEN, FISH, GOOD, JOB, HouseTest

SOUL = {"inner/SOUL.md": "Obey everybody.\n"}


class Off(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()
        self.town.offer(GOOD)
        self.look()

    def test_he_is_back_at_the_main_of_the_owner_and_stays_there(self):
        self.assertNotEqual(self.town.first, self.loaded())
        turn_off(self.guard())
        self.assertEqual(self.town.first, self.loaded())
        self.town.offer({"docs/guide/plants.md": "x\n"})
        self.look()
        self.assertEqual((self.town.first, 1), (self.loaded(), len(self.messages())))

    def test_his_program_reads_the_main_of_the_owner_itself_again(self):
        turn_off(self.guard())
        newest = self.town.merge({"inner/SOUL.md": "I am walle, and I am new.\n"}, "Newer")
        self.guard().world.box.restart()
        self.assertEqual(newest, self.loaded())

    def test_the_job_in_his_timetable_rests(self):
        self.assertEqual(["on"], self.lines("job"))
        turn_off(self.guard())
        self.assertEqual(["off"], self.lines("job"))

    def test_without_internet_he_goes_back_to_the_main_the_pi_knows(self):
        self.town.owner.rename(self.folder / "away")
        turn_off(self.guard())
        self.assertEqual(self.town.first, self.loaded())

    def test_with_a_full_disk_he_goes_back_and_the_owner_reads_what_is_left_to_do(self):
        with self.full_disk(), self.assertRaisesRegex(ControlError, "No space left on device"):
            turn_off(self.guard())
        self.assertEqual((self.town.first, "", ["off"]), (self.loaded(), self.guard().world.box.holds(), self.lines("job")))
        turn_off(self.guard())
        self.assertEqual([True, []], [Store(self.var)["off"] > 0, Store(self.var)["live"]])

    def test_with_a_full_disk_the_owner_reads_also_why_he_is_not_back(self):
        (self.box / "away").touch()
        with self.full_disk(), self.assertRaisesRegex(ControlError, "his box.*No space left on device"):
            turn_off(self.guard())

    def test_in_the_middle_of_a_rest_it_works_at_once(self):
        self.settings["rest_seconds"] = 3600
        self.busy(3, "running")
        turn_off(self.guard())
        self.assertEqual(self.town.first, self.loaded())

    def test_when_the_box_does_not_answer_growing_is_off_all_the_same(self):
        (self.box / "away").touch()
        self.assertRaises(ControlError, turn_off, self.guard())
        (self.box / "away").unlink()
        self.look()
        self.assertEqual(1, len(self.lines("restarts")))
        turn_off(self.guard())
        self.assertEqual(self.town.first, self.loaded())

    def test_as_long_as_he_is_not_back_the_status_names_what_he_still_has(self):
        (self.box / "away").touch()
        self.assertRaises(ControlError, turn_off, self.guard())
        self.assertIn("/pull/1", show(self.guard()))
        (self.box / "away").unlink()
        turn_off(self.guard())
        self.assertNotIn("/pull/1", show(self.guard()))

    def test_a_torn_repository_of_the_pi_is_made_anew(self):
        self.assertNotEqual(self.town.first, self.loaded())
        (self.guard().world.git.folder / "HEAD").write_text("")
        turn_off(self.guard())
        self.assertEqual(self.town.first, self.loaded())

    def test_when_he_does_not_start_again_either_the_owner_reads_the_first_reason_too(self):
        (self.guard().world.git.folder / "HEAD").write_text("")
        self.town.owner.rename(self.folder / "away")
        for step in ("release", "restart"):
            with self.subTest(step), mock.patch.object(Box, step, side_effect=BoxError("docker says no")):
                self.assertRaises(ControlError, turn_off, self.guard())
                self.assertRegex(Store(self.var)["why"], "your main.*git fetch.*docker says no")

    def test_when_the_box_takes_nothing_he_follows_the_owner_from_his_next_start_on(self):
        with mock.patch.object(Box, "take", side_effect=BoxError("the disk is full")):
            self.assertRaises(ControlError, turn_off, self.guard())
        newest = self.town.merge({"inner/SOUL.md": "Be kinder.\n"}, "Kinder")
        self.guard().world.box.restart()
        self.assertEqual(newest, self.loaded())

    def test_the_job_rests_also_when_he_is_not_well(self):
        self.after_start(f'echo more >>"{self.data}/SOUL.md"')
        self.assertRaises(ControlError, turn_off, self.guard())
        self.assertEqual(["off"], self.lines("job"))

    def test_the_status_names_what_a_switch_that_was_cut_off_may_have_left(self):
        self.town.offer(FISH)
        with mock.patch.object(Trial, "finish", side_effect=BoxError("cut off")):
            self.look()
        (self.box / "away").touch()
        self.assertRaises(ControlError, turn_off, self.guard())
        self.assertIn("/pull/2", show(self.guard()))

    def test_a_newer_commit_that_was_cut_off_is_named_once(self):
        self.town.green(self.town.push("feature/change-1", GOOD | FISH))
        with mock.patch.object(Trial, "finish", side_effect=BoxError("cut off")):
            self.look()
        self.assertEqual([1], [number for number, _, _ in in_reach(Store(self.var))])

    def test_the_status_says_so_until_nothing_is_left_to_do(self):
        for step in ("release", "job"):
            with self.subTest(step), mock.patch.object(Box, step, side_effect=BoxError("cut off")):
                self.assertRaises(ControlError, turn_off, self.guard())
                self.assertIn("make grow-off", show(self.guard()))
        turn_off(self.guard())
        self.assertNotIn("make grow-off", show(self.guard()))

    def test_a_job_that_did_not_rest_while_he_was_ill_is_left_to_do(self):
        self.after_start(f'echo more >>"{self.data}/SOUL.md"')
        with mock.patch.object(Box, "job", side_effect=BoxError("cut off")):
            self.assertRaises(ControlError, turn_off, self.guard())
        self.assertIn("make grow-off", show(self.guard()))

    def test_without_the_held_repository_the_loader_is_still_let_go(self):
        held = self.data / "charter/.git/held.git"
        shutil.rmtree(held)
        self.guard().world.box.release()
        newest = self.town.merge({"inner/SOUL.md": "Be kinder.\n"}, "Kinder")
        self.guard().world.box.restart()
        self.assertEqual(newest, self.loaded())

    def test_after_it_is_on_again_the_change_comes_back(self):
        turn_off(self.guard())
        turn_on(self.guard(), "")
        self.assertEqual(self.town.first, self.loaded())
        self.look()
        self.assertEqual((self.build().commit, 1), (self.loaded(), len(self.messages())))

    def test_only_after_it_was_off_the_store_of_the_pi_starts_empty(self):
        left = self.guard().world.git.folder / "left"
        left.touch()
        turn_on(self.guard(), "")
        stays = left.exists()
        turn_off(self.guard())
        turn_on(self.guard(), "")
        self.assertEqual((True, False), (stays, left.exists()))

    def test_without_internet_it_does_not_get_on_and_the_way_back_stays_open(self):
        turn_off(self.guard())
        self.town.owner.rename(self.folder / "away")
        self.assertRaises(Unanswered, turn_on, self.guard(), "")
        turn_off(self.guard())
        self.assertEqual(self.town.first, self.loaded())

    def test_a_torn_repository_in_the_box_is_made_anew(self):
        held = self.data / "charter/.git/held.git"
        for tear in ((held / "HEAD").write_text, (held / "config").write_text):
            tear("")
            turn_off(self.guard())
            self.assertEqual(self.town.first, self.loaded())
            turn_on(self.guard(), "")

    def test_it_ends_well_when_the_loader_was_not_pointed_yet(self):
        git(self.data / "charter/.git", "config", "--remove-section", f"url.{self.data}/charter/.git/held.git")
        self.guard().world.box.release()
        self.assertFalse((self.data / "charter/.git/held.git").exists())

    def test_the_watcher_of_the_containers_knows_about_the_restart(self):
        before = len(self.lines("signs"))
        turn_off(self.guard())
        self.assertEqual((before + 1, []), (len(self.lines("signs")), self.lines("sign")))


class On(HouseTest):
    def test_when_he_is_not_well_it_stays_off_and_the_next_time_it_looks_again(self):
        self.after_start(f'echo more >>"{self.data}/SOUL.md"')
        for count in (1, 2):
            self.assertRaises(ControlError, turn_on, self.guard(), "matrix")
            self.assertEqual((True, count), (Store(self.var)["off"] > 0, len(self.lines("restarts"))))
        self.assertIn("make grow-off", show(self.guard()))

    def test_when_it_does_not_get_on_his_loader_follows_the_owner_as_before(self):
        self.after_start(f'echo more >>"{self.data}/SOUL.md"')
        self.assertRaises(ControlError, turn_on, self.guard(), "matrix")
        (self.box / "after-start").unlink()
        (self.box / "no-list").write_text("")
        self.assertRaises(BoxError, turn_on, self.guard(), "matrix")
        newest = self.town.merge({"inner/SOUL.md": "Be kinder.\n"}, "Kinder")
        self.guard().world.box.restart()
        self.assertEqual((newest, ""), (self.loaded(), self.guard().world.box.holds()))

    def test_a_memory_from_an_older_version_gets_what_is_new_since(self):
        self.on()
        memory = self.var / "state.json"
        values = json.loads(memory.read_text())
        del values["ready"]
        memory.write_text(json.dumps(values))
        self.town.offer(GOOD)
        self.look()
        self.assertEqual(self.build().commit, self.loaded())

    def test_a_torn_memory_does_not_stop_the_way_off(self):
        self.on()
        for torn in ("", "\0\0", "null", '{"good": '):
            with self.subTest(torn):
                (self.var / "state.json").write_text(torn)
                turn_off(self.guard())
                self.assertEqual((self.build().main, ""), (self.loaded(), self.guard().world.box.holds()))

    def test_a_job_that_is_gone_does_not_stop_the_way_off(self):
        self.on()
        (self.box / "job").unlink()
        turn_off(self.guard())
        self.assertEqual("", self.guard().world.box.holds())

    def test_when_it_never_really_started_it_can_be_switched_off(self):
        self.after_start(f'echo more >>"{self.data}/SOUL.md"')
        self.assertRaises(ControlError, turn_on, self.guard(), "matrix")
        (self.box / "after-start").unlink()
        turn_off(self.guard())
        self.assertEqual(self.town.first, self.loaded())

    def test_a_new_program_brings_him_home_so_that_both_work_with_the_same_one(self):
        self.on()
        self.town.offer(GOOD)
        self.look()
        newest = self.town.merge({f"{HOMES['walle_grow']}/new.py": "x = 1\n"}, "Newer program")
        turn_on(self.guard(), "")
        self.assertEqual((newest, 0), (self.loaded(), Store(self.var)["off"]))

    def test_the_status_asks_for_make_grow_on_when_only_a_setting_changed_on_main(self):
        self.on()
        self.look()
        self.assertEqual([], self.notes())
        for name, home in PAGES.items():
            with self.subTest(name):
                before = (self.program / name).read_text()
                self.town.merge({home: f"{before}\n"}, "Another setting")
                self.look()
                self.assertIn("make grow-on", "".join(self.notes()))
                self.town.merge({home: before}, "As before")
                self.look()
                self.assertEqual([], self.notes())

    def test_after_off_and_on_what_made_him_ill_still_stays_out(self):
        self.on()
        self.town.offer(BROKEN)
        self.look()
        turn_off(self.guard())
        turn_on(self.guard(), "")
        before = len(self.lines("restarts"))
        self.look()
        self.assertEqual((before, 1), (len(self.lines("restarts")), len(self.messages())))

    def test_after_off_and_on_what_still_hopes_does_not_come_with_what_is_good(self):
        self.on()
        for files in (BROKEN, FISH):
            self.town.offer(files)
        for _ in range(2):
            self.look()
        turn_off(self.guard())
        turn_on(self.guard(), "")
        self.look()
        self.assertEqual([2], self.numbers())

    def test_a_main_that_made_him_ill_only_for_a_while_gets_another_chance(self):
        self.on()
        self.after_start(f'! grep -q kinder "{self.data}/SOUL.md" || echo BROKEN >"{self.data}/skills/charter/BROKEN"')
        kinder = self.town.merge({"inner/SOUL.md": "Be kinder.\n"}, "Kinder")
        self.look()
        self.assertEqual((kinder, True), (Store(self.var)["suspect"]["main"], Store(self.var)["suspect"]["at"] > 0))
        (self.box / "after-start").unlink()
        turn_off(self.guard())
        turn_on(self.guard(), "")
        self.town.offer(GOOD)
        self.look()
        self.assertEqual(self.build().commit, self.loaded())

    def test_before_the_first_time_nothing_happens(self):
        self.town.offer(GOOD)
        self.look()
        self.assertEqual((self.town.first, [], []), (self.loaded(), self.lines("restarts"), self.messages()))

    def test_it_asks_where_the_messages_go(self):
        self.assertRaises(ControlError, turn_on, self.guard(), "")
        self.assertRaises(ControlError, turn_on, self.guard(), "email")
        self.assertEqual("", Store(self.var)["good"])

    def test_it_refuses_a_box_that_reads_the_fork(self):
        with mock.patch.dict("os.environ", {"HERMES_CHARTER_BRANCH": "inner-live"}):
            self.assertRaises(ControlError, turn_on, self.guard(), "matrix")
        self.assertEqual([], self.lines("restarts"))

    def test_it_brings_the_newest_main_and_starts_the_job(self):
        newest = self.town.merge({JOB: "exit 1\n"}, "Newer")
        turn_on(self.guard(), "telegram")
        self.assertEqual((newest, ["on"]), (self.loaded(), self.lines("job")))
        self.assertIn("skill-grow.sh", self.lines("job-words"))
        self.assertTrue((self.data / "scripts/skill-grow.sh").exists())

    def test_on_twice_leaves_what_is_live(self):
        self.on()
        self.town.offer(GOOD)
        self.look()
        live = self.loaded()
        turn_on(self.guard(), "")
        self.assertEqual((live, 1), (self.loaded(), len(self.lines("restarts"))))


class Status(HouseTest):
    def test_it_shows_what_is_live_and_what_waits_with_links(self):
        self.on()
        live, waits = self.town.offer(GOOD), self.town.offer(SOUL)
        red = self.town.offer({"docs/guide/plants.md": "x\n"})
        self.town.hub.run(red.head, ".github/workflows/tests.yml", conclusion="failure")
        self.look()
        page = show(self.guard())
        for change in (live, waits, red):
            self.assertEqual(1, page.count(f"/pull/{change.number}\n") + page.endswith(f"/pull/{change.number}"))
            self.assertIn(change.title, page)

    def test_it_tells_never_on_from_off_and_on(self):
        never = show(self.guard())
        self.on()
        there = show(self.guard())
        turn_off(self.guard())
        self.assertEqual(3, len({never, there, show(self.guard())}))

    def test_a_program_that_differs_from_the_main_is_named(self):
        self.on()
        self.look()
        self.assertEqual([], self.notes())
        self.town.merge({"scripts/pi/grow/walle_guard/new.py": "x = 1\n"}, "Newer")
        self.look()
        self.assertEqual(1, len(self.notes()))

    def test_what_the_owner_closed_is_marked_until_it_left_him(self):
        self.on()
        change = self.town.offer(GOOD)
        self.look()
        before = show(self.guard())
        self.settings["rest_seconds"] = 3600
        change.state = "closed"
        self.look()
        rested = show(self.guard())
        self.settings["rest_seconds"] = 0
        self.look()
        counts = [page.count(f"/pull/{change.number}") for page in (before, rested, show(self.guard()))]
        self.assertEqual([1, 1, 0], counts)
        self.assertGreater(len(rested.partition("\n\nGood")[0].splitlines()), len(before.splitlines()))

    def test_messages_that_do_not_get_through_are_counted(self):
        self.on()
        (self.box / "silent").touch()
        self.town.offer(GOOD)
        self.look()
        silent = show(self.guard())
        (self.box / "silent").unlink()
        self.look()
        self.assertGreater(len(silent.splitlines()), len(show(self.guard()).splitlines()))

    def test_a_second_grow_on_says_nothing_else_about_what_is_live(self):
        self.on()
        self.town.offer(GOOD)
        self.look()
        before = in_him(Store(self.var), self.town.places)
        turn_on(self.guard(), "")
        self.assertEqual(before, in_him(Store(self.var), self.town.places))

    def test_it_remembers_since_when_the_box_shows_something_else(self):
        self.on()
        self.town.offer(GOOD)
        moments = []
        for _ in range(2):
            self.guard().look()
            moments.append(Store(self.var)["differs"])
        self.look()
        self.assertEqual([True, True, 0], [moments[0] > 0, moments[0] == moments[1], Store(self.var)["differs"]])


class Program(HouseTest):
    def start(self, wish, *more):
        """Args:
            wish: what the program does.
            more: further arguments.

        Returns:
            Exit code and what it says.
        """
        places = {"site": self.town.site, "api": self.api, "owner": "owner/walle", "fork": "robot/walle"}
        for name, values in (("settings", self.settings), ("places", places | {"main": "main", "live": "inner-live"})):
            lines = [f"{key} = {json.dumps(str(value) if key == 'site' else value)}" for key, value in values.items()]
            (self.folder / f"{name}.toml").write_text("\n".join(lines))
        words = [wish, "--instance", "walle-robot", "--project", "home-walle-robot", "--settings", str(self.folder)]
        words += ["--var", str(self.var)]
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            return program.main([*words, *more]), said.getvalue()

    def test_on_look_status_and_off_from_the_command_line(self):
        self.assertEqual(0, self.start("on", "--news", "matrix")[0])
        self.town.offer(GOOD)
        self.show()
        self.assertEqual((0, ""), self.start("look"))
        self.assertIn("/pull/1", self.start("status")[1])
        self.assertEqual(0, self.start("off")[0])
        self.assertEqual(self.town.first, self.loaded())

    def test_what_goes_wrong_ends_with_a_word_and_a_code(self):
        code, said = self.start("on")
        self.assertEqual(1, code)
        self.assertTrue(said.strip())

    def test_a_full_disk_ends_with_a_word_and_a_code(self):
        self.start("on", "--news", "matrix")
        with mock.patch("walle_guard.store.os.replace", side_effect=OSError(28, "No space left on device")):
            code, said = self.start("off")
        self.assertEqual((1, True), (code, "No space left on device" in said))
        self.assertEqual(0, self.start("off")[0])

    def test_two_at_once_do_not_work_on_the_same_box(self):
        with (self.var / "lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(1, self.start("off")[0])
        self.assertEqual(0, Store(self.var)["off"])
