from unittest import TestCase, mock

from walle_grow.git import LARGEST_PACK, GitError, Limit, Unanswered
from walle_grow.github import Github
from walle_grow.rules import PLACE, RulesError, read
from walle_grow.state import Past, gather

from tests.pi.grow._town import MODEL, START, TownTest, git, skill, skill_that, write

LIGHT = "inner/skills/home/walle-light-switch/SKILL.md"
NEW = "inner/skills/care/walle-plant-water/SKILL.md"
FILES = {NEW: skill("walle-plant-water")}
TESTS, QUALITY = ".github/workflows/tests.yml", ".github/workflows/quality.yml"


class Commits(TownTest):
    def test_every_model_of_the_list_goes_live(self):
        for number, model in enumerate(self.rules().models):
            self.town.offer({f"docs/guide/{number}.md": "x\n"}, message=f"Page\n\nModel: {model}\n")
        self.assertEqual({}, self.turns())

    def test_a_commit_without_a_model_waits_for_the_owner(self):
        self.town.offer(FILES, message="Water the plants\n")
        self.assertEqual({1: {"owner"}}, self.turns())

    def test_a_model_that_is_not_on_the_list_waits_for_the_owner(self):
        self.town.offer(FILES, message="Water the plants\n\nModel: Tiny 1\n")
        self.assertEqual({1: {"owner"}}, self.turns())

    def test_a_second_model_line_with_a_strange_name_waits_for_the_owner(self):
        self.town.offer(FILES, message=f"Water the plants\n\n{MODEL}\nModel: Tiny 1\n")
        self.assertEqual({1: {"owner"}}, self.turns())

    def test_one_older_commit_without_a_model_holds_all_back(self):
        old = write(self.town.fork, FILES, "Water the plants\n", self.town.first)
        self.town.offer({"docs/guide/plants.md": "x\n"}, start=old)
        self.assertEqual({1: {"owner"}}, self.turns())

    def test_a_draft_waits_for_walle(self):
        self.town.offer(FILES).draft = True
        self.assertEqual({1: {"walle"}}, self.turns())


class Checks(TownTest):
    def offer(self):
        """Returns:
            Newest commit of an open pull request that no check has seen.
        """
        head = self.town.push("feature/plants", FILES)
        self.town.open("feature/plants", "Water the plants")
        return head

    def test_without_a_check_it_waits(self):
        self.offer()
        self.assertEqual({1: {"github"}}, self.turns())

    def test_with_one_of_two_checks_it_waits(self):
        self.town.hub.run(self.offer(), TESTS)
        self.assertEqual({1: {"github"}}, self.turns())

    def test_a_check_that_still_runs_holds_it_back(self):
        head = self.offer()
        self.town.green(head)
        self.town.hub.run(head, TESTS, status="in_progress", conclusion=None)
        self.assertEqual({1: {"github"}}, self.turns())

    def test_another_check_of_the_owner_that_still_runs_holds_it_back(self):
        head = self.offer()
        self.town.green(head)
        self.town.hub.run(head, ".github/workflows/new.yml", status="queued", conclusion=None)
        self.assertEqual({1: {"github"}}, self.turns())

    def test_a_red_check_is_the_turn_of_walle(self):
        for ending in ("failure", "cancelled", "skipped", "neutral", "timed_out", "stale"):
            with self.subTest(ending):
                self.town.hub.requests.clear()
                self.town.hub.runs.clear()
                head = self.offer()
                self.town.green(head)
                self.town.hub.run(head, QUALITY, conclusion=ending)
                self.assertEqual({1: {"walle"}}, self.turns())

    def test_checks_that_github_holds_back_are_the_turn_of_the_owner(self):
        self.town.hub.run(self.offer(), TESTS, conclusion="action_required")
        self.assertEqual({1: {"owner"}}, self.turns())

    def test_an_answer_with_a_hole_is_no_answer(self):
        self.town.green(self.offer())
        del self.town.hub.runs[0]["run_number"]
        self.assertRaises(Unanswered, self.build)

    def test_the_newest_run_of_a_check_counts(self):
        head = self.offer()
        self.town.hub.run(head, TESTS, conclusion="failure")
        self.town.green(head)
        self.assertEqual({}, self.turns())

    def test_green_on_an_older_commit_does_not_count(self):
        change = self.town.offer(FILES)
        self.assertEqual({}, self.turns())
        self.town.push(change.branch, {"docs/guide/plants.md": "x\n"}, start=change.head)
        self.assertEqual({1: {"github"}}, self.turns())

    def test_a_green_check_of_somebody_else_does_not_count(self):
        head = self.offer()
        for path in (TESTS, QUALITY):
            self.town.hub.run(head, path, repository={"full_name": "robot/walle"})
        self.town.hub.run(head, "dynamic/some-app/check")
        self.assertEqual({1: {"github"}}, self.turns())

    def test_a_green_check_of_a_push_does_not_count(self):
        head = self.offer()
        for path in (TESTS, QUALITY):
            self.town.hub.run(head, path, event="push")
        self.assertEqual({1: {"github"}}, self.turns())


class Origins(TownTest):
    def test_only_open_pull_requests_of_walle_to_the_main_count(self):
        for wrong in ({"home": "other/walle"}, {"base": "next"}, {"state": "closed"}):
            change = self.town.offer({"docs/guide/plants.md": "x\n"}, branch="feature/plants")
            for name, value in wrong.items():
                setattr(change, name, value)
        state = self.build()
        self.assertEqual((self.town.first, (), ()), (state.commit, state.joined, state.waiting))

    def test_a_change_that_was_closed_waits_for_the_owner_under_every_other_name(self):
        self.town.offer(FILES).state = "closed"
        self.town.offer(FILES, message=f"Once more\n\n{MODEL}\n")
        head = self.town.hub.requests[0].head
        git(self.town.fork, "update-ref", "refs/heads/feature/again", head)
        self.town.open("feature/again", "Again")
        self.assertEqual({2: {"owner"}, 3: {"owner"}}, self.turns())

    def test_a_skill_that_was_closed_waits_also_when_a_word_in_it_is_new(self):
        self.town.offer(FILES).state = "closed"
        self.town.offer({NEW: f"{FILES[NEW]}Often.\n"})
        self.assertEqual({2: {"owner"}}, self.turns())

    def test_the_same_page_that_was_closed_waits_too(self):
        self.town.offer({"docs/guide/plants.md": "x\n"}).state = "closed"
        self.town.offer({"docs/guide/plants.md": "x\n"})
        self.assertEqual({2: {"owner"}}, self.turns())

    def test_other_changes_beside_a_closed_or_merged_one_go_live(self):
        self.town.offer({LIGHT: skill_that("walle-light-switch", "blinks")}).state = "closed"
        self.town.offer({"docs/guide/lamps.md": "x\n"})
        self.town.offer(FILES).state = "merged"
        self.town.offer(FILES)
        self.assertEqual(({}, [2, 4]), (self.turns(), self.numbers()))

    def test_a_file_of_a_closed_one_waits_until_the_owner_changed_it_themselves(self):
        self.town.offer({LIGHT: skill_that("walle-light-switch", "blinks")}).state = "closed"
        self.town.offer({LIGHT: skill_that("walle-light-switch", "shines")})
        self.assertEqual({2: {"owner"}}, self.turns())
        newer = self.town.merge({LIGHT: skill_that("walle-light-switch", "glows")}, "Mine")
        git(self.town.fork, "fetch", "--quiet", str(self.town.owner), "main")
        self.town.offer({LIGHT: skill_that("walle-light-switch", "shines")}, start=newer)
        self.assertEqual([3], self.numbers())

    def test_a_file_of_a_closed_one_is_free_when_the_owner_changed_it_and_set_it_back(self):
        self.town.offer({LIGHT: skill_that("walle-light-switch", "blinks")}).state = "closed"
        self.town.merge({LIGHT: skill_that("walle-light-switch", "glows")}, "Mine")
        self.town.merge({LIGHT: START[LIGHT]}, "As before")
        self.town.offer({LIGHT: skill_that("walle-light-switch", "shines")})
        self.assertEqual([2], self.numbers())

    def take_in(self):
        change = self.town.offer({LIGHT: skill_that("walle-light-switch", "blinks")})
        change.merge = self.town.merge({LIGHT: skill_that("walle-light-switch", "blinks")}, "Yes", change.head)
        change.state = "merged"

    def test_a_file_of_one_the_owner_undid_is_free_only_when_they_changed_it_after_that(self):
        self.take_in()
        self.town.merge({LIGHT: skill_that("walle-light-switch", "blinks less")}, "Hm")
        self.town.merge({LIGHT: START[LIGHT]}, "No")
        self.town.offer({LIGHT: skill_that("walle-light-switch", "shines")})
        self.assertEqual({2: {"owner"}}, self.turns())
        self.town.merge({LIGHT: skill_that("walle-light-switch", "glows")}, "Mine")
        self.town.merge({LIGHT: START[LIGHT]}, "As before")
        self.assertEqual([2], self.numbers())

    def test_a_file_of_one_the_owner_took_in_and_undid_twice_still_waits(self):
        self.take_in()
        for text in (START[LIGHT], skill_that("walle-light-switch", "blinks"), START[LIGHT]):
            self.town.merge({LIGHT: text}, "Hm")
        self.town.offer({LIGHT: skill_that("walle-light-switch", "shines")})
        self.assertEqual({2: {"owner"}}, self.turns())

    def test_a_skill_that_was_closed_waits_in_every_other_folder(self):
        self.town.offer(FILES).state = "closed"
        other = "inner/skills/home/walle-plant-water/SKILL.md"
        self.town.offer({other: skill_that("walle-plant-water", "gives the plants something to drink")})
        self.town.offer({"inner/skills/home/walle-fish-feed/SKILL.md": skill("walle-fish-feed")})
        self.assertEqual(({2: {"owner"}}, [3]), (self.turns(), self.numbers()))

    def test_an_earlier_one_waits_only_when_it_holds_all_of_the_closed_one(self):
        self.town.offer({LIGHT: skill_that("walle-light-switch", "blinks")})
        self.town.offer({**FILES, "docs/guide/plants.md": "x\n"})
        self.town.offer({LIGHT: skill_that("walle-light-switch", "shines")}).state = "closed"
        self.town.offer(FILES).state = "closed"
        self.assertEqual(({2: {"owner"}}, [1]), (self.turns(), self.numbers()))

    def test_a_closed_one_counts_also_when_it_went_to_another_branch(self):
        self.town.offer(FILES).state = "closed"
        self.town.hub.requests[0].base = "next"
        self.town.offer({**FILES, "docs/guide/plants.md": "x\n"})
        self.assertEqual({2: {"owner"}}, self.turns())

    def test_a_closed_one_whose_fork_is_gone_stays_closed(self):
        self.town.offer(FILES).state = "closed"
        self.town.hub.requests[0].is_gone = True
        self.town.offer({**FILES, "docs/guide/plants.md": "x\n"})
        self.assertEqual({2: {"owner"}}, self.turns())

    def test_a_closed_one_that_github_shows_but_does_not_send_ends_the_look(self):
        self.town.offer(FILES).state = "closed"
        self.town.offer({"docs/guide/plants.md": "x\n"})
        fetch = self.git.fetch

        def without(address, wanted):
            if not any("pull/1/" in there for there in wanted):
                fetch(address, wanted)

        with mock.patch.object(self.git, "fetch", without):
            self.assertRaises(GitError, self.build)
        self.assertEqual([2], self.numbers())

    def test_a_git_that_was_stopped_is_no_answer_and_three_times_blame_the_commit(self):
        self.town.offer(FILES)
        self.town.offer({"docs/guide/plants.md": "x\n"})
        head, call = self.town.hub.requests[0].head, self.git.call

        def torn(words, given, extra, limit):
            if words[0] == "merge-base" and words[-1] == head:
                raise GitError("git merge-base ended with status -9")
            return call(words, given, extra, limit)

        for state, brought in (("open", [2]), ("closed", [2])):
            self.town.hub.requests[0].state = state
            with self.subTest(state), mock.patch.object(self.git, "call", torn):
                for _ in range(3):
                    self.assertRaises(GitError, self.build)
                self.assertEqual(brought, self.numbers())
                self.assertEqual([1] if state == "closed" else [], self.unread())
            self.assertEqual([], self.unread())
        self.town.offer(FILES)
        self.assertEqual({3: {"owner"}}, self.turns())

    def test_a_closed_one_whose_commit_is_gone_changes_nothing(self):
        self.town.offer(FILES).state = "closed"
        self.build()
        git(self.town.owner, "update-ref", "-d", "refs/pull/1/head")
        self.town.offer({"docs/guide/plants.md": "x\n"})
        self.assertEqual([2], self.numbers())
        self.assertEqual("refs/pull/2", self.git.text("for-each-ref", "--format=%(refname)", "refs/pull"))

    def unread(self):
        """Returns:
            The numbers of the closed ones nobody can read.
        """
        github = Github(self.api, self.town.places, "")
        return [*gather(self.git, github, self.town.places, Past({}, {}, ()), github.pulls()).unread]

    def test_a_closed_one_with_very_many_files_stays_closed(self):
        self.town.offer(FILES | {f"docs/guide/{number}.md": "x\n" for number in range(300)}).state = "closed"
        self.town.offer(FILES)
        with mock.patch("walle_grow.look.FOREIGN", Limit(60, 20000)):
            self.assertEqual({2: {"owner"}}, self.turns())

    def test_a_closed_one_that_nobody_can_read_is_named_and_holds_back_nothing(self):
        self.town.offer({f"docs/guide/{number}.md": "x\n" for number in range(300)}).state = "closed"
        self.town.offer(FILES)
        with mock.patch("walle_grow.look.CLOSED", Limit(60, 20000)):
            self.assertEqual(([2], [1]), (self.numbers(), self.unread()))

    def test_a_closed_one_that_starts_from_nothing_of_the_owner_stays_closed(self):
        alone = write(self.town.fork, {**START, **FILES, "docs/guide/start.md": "Mine.\n"}, f"Mine\n\n{MODEL}\n")
        git(self.town.fork, "update-ref", "refs/heads/feature/alone", alone)
        self.town.hub.requests[self.town.open("feature/alone", "Alone") - 1].state = "closed"
        self.town.offer(FILES)
        self.town.offer({"docs/guide/start.md": "Start here, please.\n"})
        self.assertEqual(({2: {"owner"}}, [3]), (self.turns(), self.numbers()))

    def test_one_large_answer_that_breaks_off_does_not_make_the_no_forgotten(self):
        self.town.offer(FILES).state = "closed"
        self.town.offer(FILES)
        with mock.patch.object(self.git, "clean", return_value=LARGEST_PACK), mock.patch.object(
            self.git, "call", side_effect=self.cut_off(self.git.call)
        ):
            self.assertRaises(GitError, self.build)
        self.assertEqual({2: {"owner"}}, self.turns())

    def cut_off(self, call):
        """Args:
            call: what starts git.

        Returns:
            The same, but nothing of a pull request arrives.
        """

        def torn(words, given, extra, limit):
            if words[0] == "fetch" and "refs/pull" in words[-1]:
                raise GitError("git fetch ended with status 128: early EOF")
            return call(words, given, extra, limit)

        return torn

    def test_a_run_for_the_same_commit_from_another_fork_says_nothing(self):
        change = self.town.offer(FILES)
        for path in (TESTS, QUALITY):
            self.town.hub.run(change.head, path, conclusion="action_required", head_repository={"full_name": "other/walle"})
        self.town.hub.run(change.head, TESTS, conclusion="failure", head_repository=None)
        self.assertEqual([1], self.numbers())

    def test_somebody_whose_account_is_gone_is_not_walle(self):
        self.town.offer({"docs/guide/plants.md": "x\n"})
        self.town.offer(FILES).home = ""
        self.town.hub.requests[1].is_gone = True
        self.assertEqual([1], self.numbers())

    def test_a_built_program_waits_for_the_owner(self):
        for path in ("scripts/__pycache__/water.cpython-314.pyc", "scripts/water.pyc", "scripts/water.so"):
            with self.subTest(path):
                self.town.offer({**FILES, f"inner/skills/care/walle-plant-water/{path}": "x\n"})
        self.assertEqual({"owner"}, set.union(*self.turns().values()))

    def test_nobody_else_can_close_a_change_of_walle(self):
        change = self.town.offer(FILES)
        self.town.open(change.branch, "Not mine")
        self.town.hub.requests[1].home, self.town.hub.requests[1].state = "other/walle", "closed"
        self.assertEqual([1], self.numbers())

    def test_the_same_commit_offered_to_another_branch_makes_its_checks_worthless(self):
        change = self.town.offer(FILES)
        self.town.open(change.branch, "To another branch")
        self.town.hub.requests[1].base = "next"
        self.assertEqual({1: {"walle"}}, self.turns())
        self.town.hub.requests[1].home = "other/walle"
        self.assertEqual([1], self.numbers())

    def test_no_key_is_shown_without_need(self):
        self.build()
        self.assertEqual({None}, set(self.town.hub.keys))

    def test_a_branch_that_holds_nothing_new_waits_for_walle(self):
        git(self.town.fork, "update-ref", "refs/heads/feature/old", self.town.first)
        self.town.open("feature/old", "Nothing")
        self.assertEqual({1: {"walle"}}, self.turns())


class Rules(TestCase):
    def test_a_set_of_rules_with_a_hole_is_refused(self):
        whole = START[PLACE]
        read(whole)
        for broken in (
            "",
            whole.replace("models = [", "modles = ["),
            whole.replace('tests = "tests/skills"', 'tests = ""'),
            whole.replace("largest_file = 262144", "largest_file = true"),
            whole.replace("walle-account-manage = []", "walle-account-manage = [1]"),
            whole.replace('skill_name = "walle(', 'skill_name = "walle(('),
            f"{whole}walle-order-check = []\n",
            whole.partition("[protected]")[0],
        ):
            with self.subTest(broken[:40]):
                self.assertRaises(RulesError, read, broken)
