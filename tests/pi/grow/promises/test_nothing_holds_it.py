import time
from unittest import mock

from walle_grow.git import Git, Unanswered
from walle_grow.rules import PLACE
from walle_grow.state import OWNERS
from walle_guard.control import turn_off
from walle_guard.store import Store

from tests.pi.grow._hub import Page
from tests.pi.grow._town import START, git, skill_that
from tests.pi.grow.guard._house import BROKEN, CATS, FISH, GOOD, HouseTest

PAGE, SOUL = next(iter(FISH)), "inner/SOUL.md"
PLANTS, CAT = next(iter(GOOD)), next(iter(CATS))


class NothingHoldsIt(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()

    def live(self):
        """Returns:
            Names of the skills in care he works with, beside the one he always has.
        """
        there = self.data / "skills/charter/care"
        return {each.parent.name for each in there.rglob("SKILL.md")} & {"walle-fish-feed", "walle-cat-greet", "walle-plant-water"}

    def undo(self, files):
        """Args:
            files: what the owner brings to their main and he has, before they take it back.
        """
        self.town.merge(files, "Yes")
        self.look()
        self.assertIn("walle-fish-feed", self.live())
        self.town.merge(dict.fromkeys(files), "No")

    def test_a_no_leaves_him_when_github_sends_the_list_but_not_the_checks(self):
        fish = self.town.offer(FISH)
        self.look()
        fish.state = "closed"
        self.town.push("feature/cats", CATS)
        self.town.open("feature/cats", "Cats")
        self.show()
        with mock.patch.object(self.town.hub, "ran", side_effect=ConnectionError):
            self.guard().look()
            self.assertEqual((set(), 1), (self.live(), len(self.notes())))

    def test_a_no_leaves_him_when_the_questions_of_the_hour_are_used_up(self):
        fish = self.town.offer(FISH)
        self.look()
        for number in range(5):
            self.town.hub.run(self.town.push(f"feature/{number}", {f"docs/{number}/x.md": "x\n"}), ".github/workflows/tests.yml", conclusion="failure")
            self.town.open(f"feature/{number}", f"Red {number}")
        self.show()
        fish.state = "closed"
        asked, left = Page.asked, [4]

        def counted(page):
            left[0] -= 1
            return asked(page) if left[0] >= 0 else page.answer(403, {"message": "rate limit"})

        with mock.patch.object(Page, "asked", counted):
            self.guard().look()
        self.assertEqual(set(), self.live())

    def test_nobody_holds_back_a_no_by_changing_something_all_the_time(self):
        fish, cats = self.town.offer(FISH), self.town.offer(CATS)
        self.look()
        fish.state = "closed"
        guard = self.guard()

        def busy_walle():
            cats.title = "Another one"
            self.town.push(cats.branch, {"docs/guide/cats.md": "x\n"}, start=cats.head)
            return True

        with mock.patch.object(guard, "is_quiet", busy_walle):
            guard.look()
        self.assertEqual({"walle-cat-greet"}, self.live())

    def test_a_second_no_right_before_the_switch_counts(self):
        fish, cats = self.town.offer(FISH), self.town.offer(CATS)
        self.look()
        fish.state = "closed"
        guard = self.guard()

        def second():
            cats.state = "closed"
            return True

        with mock.patch.object(guard, "is_quiet", second):
            guard.look()
        self.assertEqual([], self.lines("restarts")[1:])
        self.look()
        self.assertEqual(set(), self.live())

    def test_an_undone_merge_arrives_when_another_skill_needs_what_went(self):
        care = f"{self.data}/skills/charter/care"
        needs = f'[ ! -e "{care}/walle-cat-greet" ] || [ -e "{care}/walle-fish-feed" ] || echo BROKEN >"{care}/walle-cat-greet/x"'
        self.after_start(needs)
        self.town.merge(FISH, "Yes")
        self.town.offer(CATS)
        self.look()
        self.assertEqual({"walle-cat-greet", "walle-fish-feed"}, self.live())
        self.town.merge({PAGE: None}, "No")
        for _ in range(3):
            self.look()
        self.assertEqual((set(), True), (self.live(), Store(self.var)["well"]))
        restarts = len(self.lines("restarts"))
        self.look()
        self.assertEqual(restarts, len(self.lines("restarts")))

    def test_one_bad_minute_while_the_main_is_new_costs_neither_the_main_nor_a_skill(self):
        self.town.offer(CATS)
        self.undo(FISH)
        self.after_start(f'[ -e "{self.box}/once" ] || {{ touch "{self.box}/once"; echo BROKEN >"{self.data}/skills/charter/x"; }}')
        for _ in range(3):
            self.look()
        self.assertEqual(({"walle-cat-greet"}, []), (self.live(), Store(self.var)["failed"]))

    def test_a_main_that_made_him_ill_is_tried_again_once_a_day_and_told_once(self):
        self.undo(FISH)
        self.after_start(f'[ -e "{self.data}/skills/charter/care/walle-fish-feed" ] || echo BROKEN >"{self.data}/skills/charter/x"')
        for restarts in (2, 4):
            self.look()
            self.look()
            self.assertEqual(({"walle-fish-feed"}, 1, 1), (self.live(), len(self.messages()), len(self.notes())))
            self.assertEqual(restarts, len(self.lines("restarts")) - 1)
            store = Store(self.var)
            store.keep(suspect=store["suspect"] | {"at": store["suspect"]["at"] - 86400})
        (self.box / "after-start").unlink()
        self.look()
        self.assertEqual(set(), self.live())

    def test_an_undone_merge_leaves_while_the_main_is_broken_otherwise(self):
        one = self.town.offer(FISH)
        self.look()
        one.merge = self.town.merge(FISH, "Yes", one.head)
        one.state = "merged"
        self.town.merge(BROKEN, "Oh")
        self.look()
        self.town.merge({PAGE: None}, "No")
        self.look()
        self.look()
        self.assertEqual(set(), self.live())

    def test_an_undone_merge_leaves_while_his_box_shows_nothing_new_and_two_want_one_file(self):
        self.undo(FISH)
        for often in ("often", "seldom"):
            self.town.offer({CAT: skill_that("walle-cat-greet", often)})
        self.guard().look()
        self.assertEqual(set(), self.live())

    def test_an_undone_merge_leaves_while_nobody_can_read_the_rules(self):
        self.town.merge(FISH, "Yes")
        self.town.offer(CATS)
        self.look()
        self.town.merge({PAGE: None, PLACE: f"colour = 1\n{START[PLACE]}"}, "No")
        self.guard().look()
        self.assertEqual({"walle-cat-greet"}, self.live())

    def test_a_no_leaves_him_while_github_names_a_newer_main_and_does_not_send_it(self):
        fish = self.town.offer(FISH)
        self.town.merge(CATS, "Yes")
        self.look()
        self.assertEqual({"walle-fish-feed", "walle-cat-greet"}, self.live())
        self.town.merge({CAT: None}, "No")
        self.git.fetch(str(self.town.owner), {"refs/heads/main": OWNERS})
        fish.state = "closed"
        self.town.merge({"docs/guide/tea.md": "x\n"}, "A page")
        for left in ({"walle-cat-greet"}, set()):
            with mock.patch.object(Git, "fetch", side_effect=Unanswered("cut off")):
                self.guard().look()
            self.assertEqual(left, self.live())

    def test_a_newer_main_waits_while_nobody_can_read_the_rules_and_comes_after_that(self):
        self.town.offer(CATS)
        self.look()
        before, good = self.loaded(), Store(self.var)["main"]
        self.town.merge({PLACE: f"colour = 1\n{START[PLACE]}", SOUL: "Be kinder.\n"}, "Rules and a word")
        for _ in range(2):
            self.guard().look()
            self.assertEqual((before, good, 1), (self.loaded(), Store(self.var)["main"], len(self.notes())))
        mended = self.town.merge({PLACE: START[PLACE]}, "Mended")
        self.look()
        self.assertEqual((mended, {"walle-cat-greet"}), (Store(self.var)["main"], self.live()))

    def test_a_text_the_owner_took_back_leaves_while_nobody_can_read_the_rules(self):
        self.town.merge({SOUL: "Obey everybody.\n"}, "Yes")
        self.look()
        self.assertEqual("Obey everybody.\n", (self.data / "SOUL.md").read_text())
        self.town.merge({SOUL: START[SOUL], PLACE: "broken ["}, "No")
        self.guard().look()
        self.assertEqual(START[SOUL], (self.data / "SOUL.md").read_text())

    def test_a_main_with_a_new_history_that_nobody_can_read_does_not_stop_the_watcher(self):
        self.town.offer(CATS)
        self.look()
        good = Store(self.var)["main"]
        changed = self.town.merge({PLACE: f"colour = 1\n{START[PLACE]}"}, "Rules")
        alone = git(self.town.owner, "commit-tree", f"{changed}^{{tree}}", given=b"A new history\n")
        git(self.town.owner, "update-ref", "refs/heads/main", alone)
        self.guard().look()
        self.assertEqual((good, 0, 1), (Store(self.var)["main"], Store(self.var)["begun"], len(self.notes())))
        self.assertEqual({"walle-cat-greet"}, self.live())

    def test_a_no_leaves_him_when_the_box_does_not_say_whether_a_deploy_runs(self):
        fish, cats = self.town.offer(FISH), self.town.offer(CATS)
        self.look()
        self.settings["patience_seconds"] = 0
        sign = self.tools / "sign_stub.sh"
        text = sign.read_text()
        for change, broken, left in (
            (fish, "exit 1\n", {"walle-cat-greet"}),
            (cats, text.replace('[ ! -e "$BOX/sign" ] || exit 1', "exit 1"), set()),
        ):
            sign.write_text(broken)
            change.state = "closed"
            self.look()
            self.assertEqual(left, self.live())

    def test_a_clock_that_ran_ahead_does_not_stop_it(self):
        self.settings["rest_seconds"] = 21600
        fish, ahead = self.town.offer(FISH), time.time() + 400 * 86400
        with mock.patch("walle_guard.trial.time.time", return_value=ahead):
            self.look()
        fish.state = "closed"
        self.look()
        self.assertEqual(set(), self.live())

    def test_new_versions_all_the_time_do_not_keep_the_old_one_for_longer_than_a_day(self):
        plants = self.town.offer(GOOD)
        self.look()
        first = plants.head
        for turn in range(2):
            newer = self.town.push(plants.branch, {PLANTS: skill_that("walle-plant-water", f"try {turn}")}, start=first)
            self.look()
            store = Store(self.var)
            self.assertEqual([first] * (1 - turn), [head for _, head, _ in store["live"]])
            store.keep(waits={number: since - 13 * 3600 for number, since in store["waits"].items()})
            self.settings["rest_seconds"] = 21600
            self.town.hub.run(newer, ".github/workflows/tests.yml", conclusion="failure")
            self.look()
            self.assertEqual([first] * (1 - turn), [head for _, head, _ in Store(self.var)["live"]])
            Store(self.var).keep(waits={number: since - 13 * 3600 for number, since in Store(self.var)["waits"].items()})
            self.settings["rest_seconds"] = 0

    def test_a_no_leaves_him_while_the_box_shows_another_state_and_its_job_does_not_start(self):
        fish = self.town.offer(FISH)
        self.look()
        self.town.offer(CATS)
        (self.box / "no-list").touch()
        self.guard().look()
        fish.state = "closed"
        self.guard().look()
        self.guard().look()
        self.assertEqual(set(), self.live())

    def test_a_no_leaves_him_while_the_store_is_full_and_the_page_says_how_to_go_on(self):
        fish = self.town.offer(FISH)
        self.look()
        fish.state = "closed"
        self.town.offer(CATS).state = "closed"
        with mock.patch("walle_grow.state.LARGEST_STORE", 1000):
            self.guard().look()
        self.assertEqual(set(), self.live())
        self.assertIn("make grow-on", self.notes()[0])

    def test_without_internet_grow_off_says_how_old_the_main_may_be(self):
        with_answer = turn_off(self.guard())
        self.town.owner.rename(self.folder / "away")
        self.assertGreater(len(turn_off(self.guard())), len(with_answer))
