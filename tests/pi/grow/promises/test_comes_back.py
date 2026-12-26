from unittest import mock

from walle_grow.git import Limit
from walle_guard.store import Store

from tests.pi.grow._town import git, skill, skill_that, write
from tests.pi.grow.guard._house import CATS, FISH, GOOD, HouseTest

PAGE = next(iter(FISH))
LIGHT = "inner/skills/home/walle-light-switch/SKILL.md"
BLINKS = {LIGHT: skill_that("walle-light-switch", "blinks")}


class ComesBack(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()

    def has(self, name):
        """Args:
            name: name of a skill.

        Returns:
            Its page as Hermes has it, "" when he has none.
        """
        found = [*(self.data / "skills/charter").rglob(f"{name}/SKILL.md")]
        return found[0].read_text() if found else ""

    def waits(self):
        """Returns:
            Numbers of those that wait for the owner.
        """
        return [row["number"] for row in Store(self.var)["report"]["waiting"] if row["who"] == "owner"]

    def refused(self, change):
        """Args:
            change: a pull request that brings back what the owner refused.

        Returns:
            Whether he does not get it, and it waits for the owner.
        """
        self.look()
        return change.number in self.waits() and change.number not in [number for number, _, _ in Store(self.var)["live"]]

    def test_an_older_one_cannot_bring_what_a_newer_closed_one_held(self):
        old = self.town.offer({"docs/guide/pond.md": "x\n"})
        self.town.offer({**FISH, "docs/guide/fish.md": "about fish\n"}).state = "closed"
        self.look()
        for text in (FISH[PAGE], skill_that("walle-fish-feed", "often")):
            with self.subTest(text):
                self.town.green(self.town.push(old.branch, {PAGE: text}, start=old.head))
                self.assertTrue(self.refused(old))

    def test_an_older_one_he_has_stays_when_the_owner_closes_a_newer_text_for_it(self):
        self.town.offer(FISH)
        self.look()
        self.town.offer({PAGE: skill_that("walle-fish-feed", "often")}).state = "closed"
        self.look()
        self.assertEqual(FISH[PAGE], self.has("walle-fish-feed"))

    def test_an_older_one_he_never_had_waits_for_the_owner_whenever_it_was_written(self):
        draft = self.town.offer({PAGE: skill_that("walle-fish-feed", "often")})
        draft.draft = True
        fish = self.town.offer(FISH)
        self.look()
        fish.state = "closed"
        self.look()
        draft.draft = False
        self.assertTrue(self.refused(draft))
        self.assertEqual("", self.has("walle-fish-feed"))

    def test_an_undone_merge_counts_also_when_a_page_it_shared_moved_on(self):
        listed = "docs/guide/skills.md"
        self.town.merge({listed: "- light\n"}, "A list")
        one = self.town.offer({**FISH, listed: "- light\n- fish\n"}, start=git(self.town.owner, "rev-parse", "main"))
        one.merge = self.town.merge({**FISH, listed: "- light\n- fish\n"}, "Yes", one.head)
        one.state = "merged"
        self.town.merge({listed: "- light\n- fish\n- dog\n"}, "Another line")
        self.look()
        undone = self.town.merge({PAGE: None, listed: "- light\n- dog\n"}, "No")
        self.assertTrue(self.refused(self.town.offer(FISH, start=undone)))

    def change_and_close(self, files):
        """Args:
            files: what the newest version of a skill he has changes, right before the owner closes it.

        Returns:
            Whether the version he had stays out under another number.
        """
        one = self.town.offer(FISH)
        self.look()
        self.assertEqual(FISH[PAGE], self.has("walle-fish-feed"))
        self.town.push(one.branch, files)
        one.state = "closed"
        self.look()
        self.assertEqual("", self.has("walle-fish-feed"))
        return self.refused(self.town.offer(FISH))

    def test_what_he_had_of_one_stays_out_when_it_got_another_name_before_the_no(self):
        self.assertTrue(self.change_and_close({"inner/skills/care/walle-fish-give/SKILL.md": skill("walle-fish-give")}))

    def test_what_he_had_of_one_stays_out_when_nothing_was_left_of_it_before_the_no(self):
        self.assertTrue(self.change_and_close({"docs/guide/start.md": "Welcome.\n"}))

    def test_what_he_had_of_one_stays_out_when_nobody_can_read_what_the_owner_closed(self):
        large = {f"docs/guide/{number}.md": "x\n" for number in range(300)}
        with mock.patch("walle_grow.look.CLOSED", Limit(60, 20000)):
            self.assertTrue(self.change_and_close(large))

    def test_one_that_was_closed_stays_out_whatever_becomes_of_the_history(self):
        plants, cats = self.town.offer(GOOD), self.town.offer(CATS)
        both = write(self.town.fork, CATS, "Both\n\nModel: Claude Opus 5.6\n", plants.head, cats.head)
        self.town.offer(FISH, start=both).state = "closed"
        for change, files in ((plants, GOOD), (cats, CATS)):
            change.merge = self.town.merge(files, "Merge", change.head)
            change.state = "merged"
        self.assertTrue(self.refused(self.town.offer(FISH, start=change.merge)))
        tree = git(self.town.owner, "rev-parse", "main^{tree}")
        alone = git(self.town.owner, "commit-tree", tree, given=b"A new history\n")
        git(self.town.owner, "update-ref", "refs/heads/main", alone)
        self.town.hub.requests[-1].home = "other/walle"
        self.assertTrue(self.refused(self.town.offer(FISH, start=alone)))

    def test_what_the_owner_merged_and_undid_does_not_come_back(self):
        for name, more in (("merge", True), ("squash", False)):
            with self.subTest(name):
                one = self.town.offer(FISH)
                self.look()
                one.merge = self.town.merge(FISH, "Yes", *([one.head] if more else []))
                one.state = "merged"
                self.look()
                undone = self.town.merge({PAGE: None}, "No")
                self.look()
                self.assertEqual("", self.has("walle-fish-feed"))
                self.assertTrue(self.refused(self.town.offer(FISH, start=undone)))
                self.town.first = undone
                self.town.hub.requests[-1].home = one.home = "other/walle"

    def test_what_the_owner_undid_leaves_also_when_another_one_holds_it(self):
        one = self.town.offer(FISH)
        self.town.offer(CATS, start=one.head)
        self.look()
        one.merge = self.town.merge(FISH, "Squash")
        one.state = "merged"
        self.look()
        self.town.merge({PAGE: None}, "No")
        self.look()
        self.look()
        self.assertEqual(("", [2]), (self.has("walle-fish-feed"), self.waits()))

    def test_a_no_counts_until_the_owner_changes_the_file_after_it(self):
        change = self.town.offer(BLINKS)
        mine = self.town.merge({LIGHT: skill_that("walle-light-switch", "glows")}, "Mine")
        change.state = "closed"
        again = self.town.offer({LIGHT: skill_that("walle-light-switch", "blinks and glows")}, start=mine)
        change.closed = "2126-12-24T08:00:00Z"
        self.assertTrue(self.refused(again))
        change.closed = "2016-12-24T08:00:00Z"
        self.look()
        self.assertIn("blinks and glows", self.has("walle-light-switch"))

    def test_a_page_of_github_with_a_hole_does_not_hide_the_older_ones(self):
        first = self.town.offer(FISH)
        first.state = "closed"
        for number in range(2, 102):
            self.town.hub.requests.append(type(first)(number, first.head, f"other/{number}", "x", home="other/walle"))
        again, listed = self.town.offer(FISH), self.town.hub.listed

        def holed(asked):
            rows, has_more = listed(asked)
            return [row for row in rows if row["number"] != 50], has_more

        with mock.patch.object(self.town.hub, "listed", holed):
            self.assertTrue(self.refused(again))

    def test_a_closed_one_counts_also_when_his_fork_has_another_name_now(self):
        one = self.town.offer(FISH)
        one.state = "closed"
        row = type(one).row

        def renamed(change):
            said = row(change)
            return said | {"head": said["head"] | {"repo": {"full_name": "somebody/else"}}} if change is one else said

        with mock.patch.object(type(one), "row", renamed):
            self.assertTrue(self.refused(self.town.offer(FISH)))
