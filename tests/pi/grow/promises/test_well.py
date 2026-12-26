import shutil
from pathlib import Path
from unittest import mock

from walle_guard.box import OWN, BoxError
from walle_guard.control import ControlError, show, turn_off, turn_on
from walle_guard.store import Store

from tests.pi.grow.guard._house import BROKEN, FISH, GOOD, HouseTest


class Ill(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()
        self.sick = f'echo more >>"{self.data}/SOUL.md"'

    def test_one_who_is_ill_without_it_too_blames_no_change_and_tries_it_again(self):
        self.after_start(self.sick)
        change = self.town.offer(GOOD)
        self.look()
        self.look()
        self.assertEqual((False, [], 1), (Store(self.var)["well"], Store(self.var)["failed"], len(self.messages())))
        self.assertNotIn("/pull/", self.messages()[0])
        restarts = len(self.lines("restarts"))
        self.look()
        self.assertEqual(restarts, len(self.lines("restarts")))
        (self.box / "after-start").unlink()
        self.guard().world.box.restart()
        self.look()
        self.assertEqual([change.number], [number for number, _, _ in Store(self.var)["live"]])

    def test_a_merge_that_mends_him_comes_while_he_is_ill(self):
        self.after_start(f'grep -q kinder "{self.data}/SOUL.md" || {self.sick}')
        self.town.offer(GOOD)
        self.look()
        self.assertFalse(Store(self.var)["well"])
        kinder = self.town.merge({"inner/SOUL.md": "Be kinder.\n"}, "Kinder")
        self.look()
        self.assertEqual((True, kinder), (Store(self.var)["well"], Store(self.var)["main"]))

    def test_one_who_is_well_without_it_blames_the_change(self):
        change = self.town.offer(BROKEN)
        self.look()
        self.assertEqual([[change.number]], [[number] for number, _ in Store(self.var)["failed"]])
        self.assertIn("/pull/1", self.messages()[0])


class Deploy(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()
        self.town.offer(GOOD)
        self.look()

    def test_grow_off_works_while_the_sign_of_a_deploy_stands_and_leaves_it_there(self):
        (self.box / "sign").write_text("a deploy\n")
        turn_off(self.guard())
        self.assertEqual((self.town.first, "a deploy\n"), (self.loaded(), (self.box / "sign").read_text()))

    def test_grow_off_works_without_a_sign_of_our_own(self):
        sign = self.tools / "sign_stub.sh"
        sign.write_text("exit 1\n")
        turn_off(self.guard())
        self.assertEqual(self.town.first, self.loaded())

    def test_grow_off_works_when_his_job_does_not_stop(self):
        (self.box / "no-list").touch()
        self.assertRaises(ControlError, turn_off, self.guard())
        self.assertEqual((self.town.first, ""), (self.loaded(), self.guard().world.box.holds()))
        (self.box / "no-list").unlink()
        turn_off(self.guard())
        self.assertEqual("", Store(self.var)["why"])

    def test_the_page_and_the_message_name_the_deploy_when_he_is_not_back(self):
        reasons = []
        for sign in ("a deploy\n", OWN):
            (self.box / "sign").write_text(sign)
            guard = self.guard()
            with mock.patch.object(guard.world.box, "script", side_effect=BoxError("no")):
                self.assertRaises(ControlError, turn_off, guard)
            reasons.append(Store(self.var)["why"])
            self.assertIn(reasons[-1], show(self.guard()))
        self.assertIn("deploy", reasons[0])
        self.assertNotIn("deploy", reasons[1])

    def test_the_page_names_the_deploy_that_holds_something_back(self):
        self.town.offer(FISH)
        (self.box / "sign").write_text("a deploy\n")
        self.look()
        held = self.notes()
        (self.box / "sign").unlink()
        self.busy(1, "running")
        self.look()
        self.assertEqual([1, 1, True], [len(held), len(self.notes()), held != self.notes()])


class Jobs(HouseTest):
    OTHER = "    Name:      weekly-review\n    Skills:    walle-skill-grow\n    Script:    skill-grow.sh\n"

    def test_a_job_that_only_speaks_of_it_is_not_taken_for_it(self):
        (self.box / "other-job").write_text(self.OTHER)
        self.on()
        self.assertTrue((self.box / "job").exists())
        turn_off(self.guard())
        self.assertEqual("off", (self.box / "job").read_text().strip())

    def test_after_off_and_on_there_is_one_job_and_not_two(self):
        self.on()
        (self.box / "job-words").unlink()
        turn_off(self.guard())
        turn_on(self.guard(), "")
        self.assertEqual((False, "on"), ((self.box / "job-words").exists(), (self.box / "job").read_text().strip()))


class Page(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()

    def test_it_says_what_comes_next_with_its_link(self):
        self.look()
        before = show(self.guard())
        self.town.offer(GOOD)
        self.busy(1, "running")
        self.look()
        self.assertEqual((False, True), ("/pull/1" in before, "/pull/1" in show(self.guard())))
        self.assertEqual([], [row["number"] for row in Store(self.var)["report"]["waiting"]])

    def test_after_grow_on_nothing_of_the_report_from_before_is_shown(self):
        self.town.offer({"Makefile": "all:\n"})
        self.look()
        self.assertIn("/pull/1", show(self.guard()))
        turn_on(self.guard(), "")
        self.assertNotIn("/pull/1", show(self.guard()))
        self.look()
        turn_off(self.guard())
        turn_on(self.guard(), "")
        self.assertNotIn("/pull/1", show(self.guard()))

    def test_one_that_waits_a_second_time_is_told_again(self):
        change = self.town.offer({"Makefile": "all:\n"})
        self.look()
        self.look()
        self.assertEqual(1, len(self.messages()))
        self.town.green(self.town.push(change.branch, GOOD))
        self.look()
        self.town.push(change.branch, {"Makefile": "all:\n"})
        self.look()
        self.assertEqual([True, False, True], ["Makefile" in message for message in self.messages()])


class Answers(HouseTest):
    def test_no_answer_of_the_box_may_be_longer_than_it_needs(self):
        self.on()
        self.after_start("head -c 200000 /dev/zero")
        flood = self.tools / "hermes"
        shutil.copy(Path(__file__).parent / "flood_stub.sh", flood)
        (self.data / "gateway_state.json").write_text(" " * 200000 + '{"gateway_state": "running", "active_agents": 0}')
        box = self.guard().world.box
        for ask in (box.is_quiet, box.restart, lambda: box.job("start"), lambda: box.say("matrix", "x")):
            self.assertRaises(BoxError, ask)

    def test_a_look_that_github_cuts_off_has_not_asked_in_vain(self):
        self.on()
        offered = [self.town.offer({f"docs/guide/{number}.md": "x\n"}) for number in range(4)]
        self.show()
        ran, left = self.town.hub.ran, []

        def tired(asked):
            left.append(asked)
            if len(left) % 3 == 0:
                raise ConnectionError
            return ran(asked)

        with mock.patch.object(self.town.hub, "ran", tired):
            self.guard().look()
            self.guard().look()
        self.assertEqual(([each.number for each in offered], 5), ([number for number, _, _ in Store(self.var)["live"]], len(left)))

    def test_what_is_live_costs_no_question(self):
        self.on()
        for number in range(4):
            name = f"walle-{number}-x"
            self.town.offer({f"inner/skills/care/{name}/SKILL.md": f"---\nname: {name}\ndescription: x\n---\n"})
        self.look()
        for _ in range(2):
            before = len(self.town.hub.keys)
            with mock.patch.object(self.town.hub, "listed", wraps=self.town.hub.listed) as listed:
                self.guard().look()
            listed.assert_called_once()
            self.assertEqual(listed.call_count, len(self.town.hub.keys) - before)

    def test_a_check_that_ran_again_and_is_red_counts_within_some_hours(self):
        self.on()
        change = self.town.offer(GOOD)
        self.look()
        self.town.hub.run(change.head, ".github/workflows/tests.yml", conclusion="failure")
        self.guard().look()
        self.assertEqual(1, len(Store(self.var)["live"]))
        with mock.patch("walle_grow.state.GREEN_SECONDS", -1):
            self.look()
        self.assertEqual([], Store(self.var)["live"])
