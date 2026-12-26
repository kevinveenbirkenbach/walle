from functools import partial
from unittest import mock

import yaml
from walle_guard.store import Store

from tests.pi.grow import REPO
from tests.pi.grow._town import git, skill_that
from tests.pi.grow.guard._house import BROKEN, CATS, FISH, GOOD, HouseTest

DAY, HOUR = 86400, 3600
CAT = next(iter(CATS))
WORKFLOWS = (".github/workflows/quality.yml", ".github/workflows/tests.yml")
OLD, NEW = "docs/guide/old.md", "docs/guide/new.md"
TEXT = "".join(f"Line {number} of the page.\n" for number in range(20))


class Checks(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()

    def waits(self):
        """Returns:
            Whose turn it is, for each pull request that waits.
        """
        return {row["number"]: row["who"] for row in Store(self.var)["report"]["waiting"]}

    def run_all(self, change, conclusion):
        """Args:
            change: a pull request.
            conclusion: how the checks end that GitHub starts for it now, by what the real workflows say.
        """
        for path in WORKFLOWS:
            wanted = yaml.safe_load((REPO / path).read_text(encoding="utf-8"))[True]["pull_request"]
            if change.base in wanted["branches"]:
                self.town.hub.run(change.head, path, conclusion=conclusion, head_branch=change.branch)

    def turns(self, change, conclusion):
        """Args:
            change: a pull request whose checks run once more while walle gets quiet.
            conclusion: how they end.

        Returns:
            That he is quiet.
        """
        self.run_all(change, conclusion)
        return True

    def checked_again(self, files):
        """Args:
            files: what the change touches.

        Returns:
            A pull request he works with, whose checks run once more and never end. From now on nothing green is
            remembered.
        """
        change = self.town.offer(files)
        self.look()
        for path in WORKFLOWS:
            self.town.hub.run(change.head, path, status="in_progress", conclusion=None)
        patch = mock.patch("walle_grow.state.GREEN_SECONDS", -1)
        patch.start()
        self.addCleanup(patch.stop)
        self.look()
        return change

    def passes(self, seconds):
        """Args:
            seconds: how long nobody looks before the next look.
        """
        store = Store(self.var)
        store.keep(waits={name: since - seconds for name, since in store["waits"].items()})
        self.look()

    def offer(self, files, base):
        """Args:
            files: what the change touches.
            base: the branch of the owner it is for.

        Returns:
            Its pull request; no check ran yet.
        """
        name = f"feature/checks-{len(self.town.hub.requests) + 1}"
        self.town.push(name, files)
        change = self.town.hub.requests[self.town.open(name, "Change") - 1]
        change.base = base
        return change

    def test_a_green_run_of_another_branch_with_the_same_commit_does_not_count(self):
        one = self.offer(FISH, "main")
        self.run_all(one, "failure")
        two = self.offer(FISH, "old")
        two.head = one.head
        for path in WORKFLOWS:
            self.town.hub.run(one.head, path, head_branch=two.branch)
        self.look()
        two.head = self.town.push(two.branch, CATS)
        self.look()
        self.assertEqual(([], {one.number: "walle"}), (self.numbers(), self.waits()))

    def test_a_run_for_another_base_does_not_count_when_the_base_changes(self):
        for path, other, files in (WORKFLOWS[0], WORKFLOWS[1], FISH), (WORKFLOWS[1], WORKFLOWS[0], CATS):
            with self.subTest(path):
                change = self.offer(files, "old")
                self.run_all(change, "success")
                self.town.hub.run(change.head, other, head_branch=change.branch)
                change.base = "main"
                self.look()
                self.assertEqual(([], "github"), (self.numbers(), self.waits()[change.number]))
        self.run_all(change, "success")
        self.look()
        self.assertEqual([change.number], self.numbers())

    def test_a_check_that_turns_red_right_before_the_switch_stops_it(self):
        for again in ("failure", "success"):
            with self.subTest(again):
                change = self.offer({"failure": FISH, "success": CATS}[again], "main")
                self.run_all(change, "success")
                self.show()
                guard, before = self.guard(), self.numbers()
                with mock.patch.object(guard, "is_quiet", partial(self.turns, change, again)):
                    guard.look()
                self.assertEqual(before, self.numbers())
        self.look()
        self.assertEqual([change.number], self.numbers())

    def test_a_live_one_whose_checks_ran_again_and_are_red_holds_back_nothing_new(self):
        old = self.town.offer(CATS)
        self.look()
        self.run_all(old, "failure")
        new = self.town.offer(FISH)
        for _ in range(3):
            self.look()
        self.assertEqual(([new.number], {old.number: "walle"}), (self.numbers(), self.waits()))

    def test_what_main_and_the_change_both_moved_waits_until_it_is_brought_up_to_date(self):
        page = {"docs/guide/start.md": "Hello\n", OLD: TEXT}
        start = self.town.merge(page, "A page")
        moved = self.town.offer({OLD: None, NEW: TEXT}, start=start)
        other = self.town.offer(GOOD, start=start)
        now = self.town.merge({OLD: None}, "Not needed")
        self.look()
        self.assertEqual(([other.number], {moved.number: "walle"}), (self.numbers(), self.waits()))
        self.town.green(self.town.push(moved.branch, {NEW: TEXT}, start=now))
        self.look()
        self.assertEqual({}, self.waits())

    def test_while_github_does_not_know_whether_it_fits_only_what_is_new_waits(self):
        live = self.town.offer(CATS)
        self.look()
        new = self.town.offer(FISH)
        with mock.patch.object(self.town.hub, "fits", return_value=None):
            self.look()
            self.assertEqual(([live.number], {new.number: "github"}), (self.numbers(), self.waits()))
        self.look()
        self.assertEqual({}, self.waits())

    def test_a_version_he_has_stays_when_main_moves_while_a_newer_one_is_checked(self):
        change = self.town.offer(CATS)
        self.look()
        self.town.push(change.branch, FISH, start=change.head)
        self.town.merge({"docs/guide/start.md": "Hello again\n"}, "A page")
        self.look()
        self.assertEqual([change.number], self.numbers())

    def test_what_he_has_stays_when_main_moves_and_github_does_not_know_yet_whether_it_fits(self):
        kept, merged = self.town.offer(CATS), self.town.offer(FISH)
        self.look()
        before = self.lines("restarts")
        self.town.merge(FISH, "Take it over", merged.head)
        merged.state, merged.merge = "merged", git(self.town.owner, "rev-parse", "refs/heads/main")
        with mock.patch.object(self.town.hub, "fits", return_value=None):
            self.look()
        self.assertEqual(([kept.number], before), (self.numbers(), self.lines("restarts")))
        self.assertTrue((self.data / "skills/charter/care/walle-cat-greet/SKILL.md").exists())

    def test_what_he_has_stays_for_a_day_while_its_checks_run_once_more(self):
        change = self.checked_again(CATS)
        self.passes(DAY - HOUR)
        self.assertEqual([change.number], self.numbers())
        self.passes(HOUR)
        self.assertEqual([], self.numbers())

    def test_one_that_waits_for_two_reasons_stands_once_on_the_page_with_both(self):
        change = self.checked_again(CATS)
        self.town.merge({CAT: skill_that("walle-cat-greet", "mine")}, "My own cats")
        self.look()
        rows = Store(self.var)["report"]["waiting"]
        self.assertEqual([(change.number, "walle", 2)], [(row["number"], row["who"], len(row["reasons"])) for row in rows])

    def test_the_day_does_not_begin_anew_when_walle_puts_it_away_for_a_moment(self):
        ways = ("draft", True, CATS), ("state", "closed", FISH), ("base", "old", GOOD)
        for number, (name, away, files) in enumerate(ways, start=1):
            with self.subTest(name):
                change = self.checked_again(files)
                before = getattr(change, name)
                self.busy(1, "running")
                setattr(change, name, away)
                self.passes(DAY - HOUR)
                self.assertEqual([number], self.numbers())
                self.busy(0, "running")
                setattr(change, name, before)
                self.passes(HOUR)
                self.assertEqual([], self.numbers())

    def newer_while_main_is_broken(self):
        """Returns:
            A pull request he works with, whose checks never end, with a newer version that is green and waits because
            the newest main of the owner made him ill twice, with the pull request and alone.
        """
        change = self.checked_again(CATS)
        self.town.merge(BROKEN, "Broken")
        for _ in range(2):
            self.look()
        self.town.green(self.town.push(change.branch, {CAT: skill_that("walle-cat-greet", "better")}, start=change.head))
        return change

    def test_the_day_counts_also_while_the_main_of_the_owner_makes_him_ill(self):
        change = self.newer_while_main_is_broken()
        self.passes(DAY - HOUR)
        self.assertEqual([change.number], self.numbers())
        self.passes(HOUR)
        self.assertEqual([], self.numbers())

    def test_it_does_not_come_back_after_its_day_when_he_falls_ill_without_it(self):
        self.newer_while_main_is_broken()
        skill, once, broken = self.data / "skills/charter/care/walle-cat-greet", self.box / "once", self.data / "skills/charter/x"
        self.after_start(f'[ -e "{skill}" ] || [ -e "{once}" ] || {{ touch "{once}"; echo BROKEN >"{broken}"; }}')
        self.passes(DAY)
        self.assertEqual((True, [], self.town.first), (once.exists(), self.numbers(), self.loaded()))

    def test_the_day_counts_also_when_a_newer_version_made_him_ill(self):
        change = self.checked_again(CATS)
        self.town.green(self.town.push(change.branch, BROKEN, start=change.head))
        self.passes(DAY - HOUR)
        self.assertEqual([change.number], self.numbers())
        self.passes(HOUR)
        self.assertEqual([], self.numbers())

    def test_what_github_cannot_merge_leaves_him_also_after_a_newer_version_came_and_went(self):
        change = self.town.offer(CATS)
        self.look()
        had = change.head
        self.town.merge({"docs/guide/start.md": "Hello again\n"}, "A page")
        with mock.patch.object(self.town.hub, "fits", return_value=False):
            self.town.push(change.branch, FISH, start=had)
            self.look()
            git(self.town.fork, "update-ref", f"refs/heads/{change.branch}", had)
            change.head = had
            self.town.show(change)
            self.look()
        self.assertEqual(([], {change.number: "walle"}), (self.numbers(), self.waits()))

    def test_a_newer_version_that_github_cannot_merge_says_so_and_he_keeps_the_one_he_has(self):
        change = self.town.offer(CATS)
        self.look()
        self.town.push(change.branch, FISH, start=change.head)
        with mock.patch.object(self.town.hub, "fits", return_value=False):
            self.look()
        self.assertEqual(([change.number], {change.number: "walle"}), (self.numbers(), self.waits()))
