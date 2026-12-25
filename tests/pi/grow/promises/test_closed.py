import shutil
from unittest import mock

from walle_grow.git import Unanswered
from walle_grow.github import Github
from walle_grow.rules import PLACE
from walle_guard.box import BoxError
from walle_guard.store import Store

from tests.pi.grow.guard.house import BROKEN, CATS, FISH, GOOD, HouseTest
from tests.pi.grow.town import skill_that


class Closed(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()
        self.fish = self.town.offer(FISH)
        self.town.offer(CATS)
        self.look()
        self.settings["patience_seconds"] = 0

    def live(self):
        """Returns:
            Numbers of the pull requests he works with.
        """
        there = self.data / "skills/charter/care"
        names = {"walle-fish-feed": 1, "walle-cat-greet": 2, "walle-plant-water": 3}
        return sorted(number for name, number in names.items() if (there / name).exists())

    def test_it_leaves_when_the_box_answers_a_side_question_with_nothing_or_nonsense(self):
        self.assertEqual([1, 2], self.live())
        breaks = {
            "the list of jobs": lambda: (self.box / "no-list").touch(),
            "busy or not": lambda: (self.data / "gateway_state.json").write_text("[" * 9),
            "the database": lambda: ((self.data / "cron").mkdir(exist_ok=True), (self.data / "cron/executions.db").write_text("x" * 5000)),
        }
        for name, broken in breaks.items():
            with self.subTest(name):
                broken()
                self.fish.state = "closed"
                self.guard().look()
                self.guard().look()
                self.assertEqual([2], self.live())
                self.fish.state = "open"
                (self.box / "no-list").unlink(missing_ok=True)
                self.busy(0, "running")
                shutil.rmtree(self.data / "cron", ignore_errors=True)
                self.look()
                self.assertEqual([1, 2], self.live())

    def test_a_question_that_fails_counts_as_busy_until_the_patience_ends(self):
        self.settings["patience_seconds"] = 3600
        (self.data / "gateway_state.json").write_text("nonsense")
        self.fish.state = "closed"
        self.look()
        self.assertEqual([1, 2], self.live())
        self.settings["patience_seconds"] = 0
        self.look()
        self.assertEqual([2], self.live())

    def test_it_leaves_while_the_newest_main_makes_him_ill_and_nothing_else_does(self):
        merged = self.town.hub.requests[1]
        merged.state = "merged"
        self.town.merge({**CATS, **BROKEN}, "Cats and something broken", merged.head)
        self.look()
        self.assertEqual([1, 2], self.live())
        self.town.offer(GOOD)
        self.fish.state = "closed"
        self.look()
        self.assertEqual([2], self.live())
        self.town.merge(GOOD, "Mended")
        self.look()
        self.assertEqual([2, 3], self.live())

    def test_it_leaves_alone_and_what_is_new_comes_with_the_next_switch(self):
        self.fish.state = "closed"
        self.town.offer(GOOD)
        self.look()
        self.assertEqual([2], self.live())
        self.look()
        self.assertEqual([2, 3], self.live())

    def test_it_leaves_while_the_fork_does_not_answer(self):
        shutil.rmtree(self.town.fork)
        self.fish.state = "closed"
        self.guard().look()
        self.assertEqual([2], self.live())

    def test_a_new_main_waits_while_github_does_not_tell_the_checks(self):
        self.town.merge(GOOD, "Something new of the owner")
        self.town.offer({"docs/guide/tea.md": "x\n"})
        with mock.patch.object(Github, "runs", side_effect=Unanswered("silent")):
            self.guard().look()
        self.assertEqual([1, 2], self.live())
        self.look()
        self.assertEqual([1, 2, 3], self.live())

    def test_what_was_closed_and_what_was_undone_both_leave_while_github_does_not_tell_the_checks(self):
        self.fish.merge, self.fish.state = self.town.merge(FISH, "Yes"), "merged"
        self.look()
        self.assertEqual([1, 2], self.live())
        self.town.merge(dict.fromkeys(FISH), "No")
        self.town.hub.requests[1].state = "closed"
        self.town.offer({"docs/guide/tea.md": "x\n"})
        with mock.patch.object(Github, "runs", side_effect=Unanswered("silent")):
            self.guard().look()
            self.assertEqual([1], self.live())
            self.guard().look()
        self.assertEqual([], self.live())

    def test_a_new_main_waits_while_github_is_silent_right_before_the_switch(self):
        self.town.merge(GOOD, "Something new of the owner")
        self.show()
        every = Github(self.api, self.town.places, "").pulls()
        with mock.patch.object(Github, "pulls", side_effect=[every, Unanswered("silent")]):
            self.guard().look()
        self.assertEqual([1, 2], self.live())
        self.look()
        self.assertEqual([1, 2, 3], self.live())

    def test_it_leaves_while_nobody_can_read_the_rules(self):
        self.town.merge({PLACE: "broken ["}, "Oh")
        self.fish.state = "closed"
        self.guard().look()
        self.assertEqual(([2], 1), (self.live(), len(self.notes())))

    def test_it_leaves_while_he_is_ill_and_nothing_new_comes(self):
        self.after_start(f'echo more >>"{self.data}/SOUL.md"')
        self.town.offer(GOOD)
        self.look()
        self.assertEqual((False, [1, 2]), (Store(self.var)["well"], self.live()))
        self.fish.state = "closed"
        self.look()
        self.assertNotIn(1, self.live())
        self.assertNotIn(3, self.live())
        (self.box / "after-start").unlink()
        self.guard().world.box.restart()
        self.look()
        self.assertEqual((True, [2, 3]), (Store(self.var)["well"], self.live()))

    def test_the_same_files_that_were_closed_under_another_number_leave_too(self):
        self.town.offer({**FISH, "docs/guide/fish.md": "x\n"}).state = "closed"
        self.look()
        self.assertEqual([1, 2], self.live())
        self.town.offer(FISH).state = "closed"
        self.look()
        self.assertEqual([2], self.live())

    def test_a_change_the_owner_closed_after_taking_it_over_by_hand_stays(self):
        self.town.merge(FISH, "By hand")
        self.fish.state = "closed"
        self.look()
        self.assertEqual(([1, 2], 1), (self.live(), len(self.lines("restarts"))))


class Newer(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()
        self.plants = self.town.offer(GOOD)
        self.look()
        self.before = self.plants.head
        self.newer = self.town.push(self.plants.branch, {next(iter(GOOD)): skill_that("walle-plant-water", "often")}, start=self.before)

    def heads(self):
        """Returns:
            The commit he has of each pull request.
        """
        return {number: head for number, head, _ in Store(self.var)["live"]}

    def test_the_last_good_version_stays_while_github_checks_and_others_come(self):
        self.town.offer(FISH)
        self.look()
        self.assertEqual({1: self.before, 2: self.town.hub.requests[1].head}, self.heads())
        self.assertEqual([1], [row["number"] for row in Store(self.var)["report"]["waiting"]])
        self.town.green(self.newer)
        self.look()
        self.assertEqual(self.newer, self.heads()[1])

    def test_it_leaves_when_a_check_is_red(self):
        self.look()
        self.assertEqual({1: self.before}, self.heads())
        self.town.hub.run(self.newer, ".github/workflows/tests.yml", conclusion="failure")
        self.look()
        self.assertEqual({}, self.heads())

    def test_after_a_day_it_leaves(self):
        self.look()
        guard = self.guard()
        guard.store.keep(waits={"1": guard.store["waits"]["1"] - 86400})
        self.look()
        self.assertEqual({}, self.heads())

    def test_a_no_of_the_owner_to_the_same_files_comes_first(self):
        self.look()
        self.town.offer(GOOD).state = "closed"
        self.look()
        self.assertEqual({}, self.heads())

    def test_a_newer_one_that_makes_him_ill_does_not_cost_the_good_one(self):
        self.town.green(self.town.push(self.plants.branch, BROKEN, start=self.before))
        self.look()
        self.look()
        self.assertEqual({1: self.before}, self.heads())
        self.assertIn("walle-plant-water", (self.data / "skills/charter/care/walle-plant-water/SKILL.md").read_text())
        self.assertEqual(2, len(self.messages()))

    def test_while_the_box_shows_another_state_the_good_one_stays(self):
        self.look()
        self.town.green(self.newer)
        with mock.patch.object(self.guard().world.box.__class__, "job", side_effect=BoxError("no")):
            self.guard().look()
            self.guard().look()
        self.assertEqual({1: self.before}, self.heads())
