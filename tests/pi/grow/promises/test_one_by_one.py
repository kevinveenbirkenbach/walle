from walle_guard.store import Store

from tests.pi.grow._town import skill_that
from tests.pi.grow.guard._house import BROKEN, CATS, FISH, GOOD, HouseTest

DAY = 86400
FISHES, PLANTS = (next(iter(files)) for files in (FISH, GOOD))


class OneByOne(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()

    def days(self, count):
        """Args:
            count: how many days pass, each with three looks that may switch.

        Returns:
            What he works with after each of them.
        """
        found = []
        for _ in range(count):
            for _ in range(3):
                self.look()
            found.append(self.numbers())
            store = Store(self.var)
            store.keep(suspect=store["suspect"] | {"at": store["suspect"]["at"] - DAY})
            store.keep(waits={number: since - DAY for number, since in store["waits"].items()})
        return found

    def falls_ill_once(self):
        self.after_start(f'[ -e "{self.box}/once" ] || {{ touch "{self.box}/once"; echo BROKEN >"{self.data}/skills/charter/x"; }}')

    def cats_need_fish(self):
        care = f"{self.data}/skills/charter/care"
        needs = f'[ ! -e "{care}/walle-cat-greet" ] || [ -e "{care}/walle-fish-feed" ] || echo BROKEN >"{care}/walle-cat-greet/x"'
        self.after_start(needs)

    def test_a_skill_survives_a_main_that_the_owner_repairs(self):
        self.town.offer(CATS)
        self.look()
        for _ in range(2):
            self.town.merge(BROKEN, "Oh")
            self.look()
            self.town.merge(dict.fromkeys(BROKEN), "No")
            self.look()
            self.assertEqual([1], self.numbers())

    def test_a_main_that_stays_broken_is_told_twice_and_costs_no_skill(self):
        self.town.offer(CATS)
        self.look()
        self.town.merge(BROKEN, "Oh")
        before = len(self.messages())
        self.assertEqual([[1]] * 4, self.days(4))
        self.assertEqual(2, len(self.messages()) - before)
        self.assertEqual(4 + 2 * 3, len(self.lines("restarts")) - 1)
        self.look()
        self.look()
        self.assertEqual([1], [number for number, _, _ in Store(self.var)["report"]["joined"]])

    def test_only_the_one_that_needs_what_went_stays_out(self):
        self.cats_need_fish()
        self.town.merge(FISH, "Yes")
        self.town.offer(CATS)
        self.town.offer(GOOD)
        self.look()
        self.assertEqual([1, 2], self.numbers())
        self.town.merge({FISHES: None}, "No")
        self.assertEqual([2], self.days(2)[-1])

    def test_two_texts_for_one_file_do_not_keep_him_restarting(self):
        for files in (BROKEN, FISH, {FISHES: skill_that("walle-fish-feed", "often")}):
            self.town.offer(files)
        self.assertEqual([2], self.days(2)[-1])
        restarts = len(self.lines("restarts"))
        self.assertEqual([[2]], self.days(1))
        self.assertEqual(restarts, len(self.lines("restarts")))

    def test_what_the_owner_undid_leaves_also_while_their_main_moves_all_the_time(self):
        self.cats_need_fish()
        self.town.merge(FISH, "Yes")
        self.town.offer(CATS)
        self.look()
        self.town.merge({FISHES: None}, "No")
        for number in range(3):
            self.look()
            self.town.merge({f"docs/guide/{number}.md": "x\n"}, "A page")
        self.assertFalse((self.data / "skills/charter/care/walle-fish-feed").exists())

    def test_one_bad_minute_with_a_new_main_takes_nothing_away_for_long(self):
        for files in (FISH, CATS, GOOD):
            self.town.offer(files)
        self.look()
        self.falls_ill_once()
        self.town.merge({"inner/SOUL.md": "Be kinder.\n"}, "Kinder")
        self.assertEqual([[1, 2, 3]], self.days(1))

    def test_what_was_new_beside_the_one_to_blame_comes(self):
        self.cats_need_fish()
        self.town.merge(FISH, "Yes")
        self.town.offer(CATS)
        self.look()
        self.town.merge({FISHES: None}, "No")
        self.town.offer(GOOD)
        self.assertEqual([2], self.days(2)[-1])

    def failed(self):
        return [number for number, _ in Store(self.var)["failed"]]

    def test_one_that_needs_a_higher_number_comes_after_it(self):
        self.cats_need_fish()
        for files in (CATS, BROKEN, FISH):
            self.town.offer(files)
        self.assertEqual([1, 3], self.days(3)[-1])
        self.assertEqual([2], self.failed())

    def test_the_second_try_of_one_never_comes_before_something_new(self):
        for files in (BROKEN, CATS):
            self.town.offer(files)
        for _ in range(3):
            self.look()
        self.town.offer(GOOD)
        self.look()
        self.assertEqual(([2, 3], []), (self.numbers(), self.failed()))
        self.look()
        self.assertEqual(([2, 3], [1]), (self.numbers(), self.failed()))

    def offer_all(self, count, *broken):
        """Args:
            count: how many new skills walle offers at once.
            broken: numbers of those that make him ill.
        """
        for number in range(1, count + 1):
            name = f"walle-{number}-x"
            says = "BROKEN" if number in broken else "helps"
            self.town.offer({f"inner/skills/care/{name}/SKILL.md": skill_that(name, says)})

    def ten(self, broken):
        """Args:
            broken: number of the one that makes him ill.

        Returns:
            What he works with after six looks, when walle offered ten new skills at once.
        """
        self.offer_all(10, broken)
        for _ in range(6):
            self.look()
        return self.numbers()

    def test_three_broken_ones_keep_nothing_good_out_and_do_not_keep_him_restarting(self):
        self.offer_all(4, 1, 2, 3)
        self.assertEqual([4], self.days(4)[-1])
        self.assertEqual({1, 2, 3}, set(self.failed()))
        restarts, last = len(self.lines("restarts")), self.messages()[-1]
        self.assertTrue(all(f"/pull/{number}" in last for number in (1, 2, 3)), last)
        self.days(1)
        self.assertEqual(restarts, len(self.lines("restarts")))

    def test_one_that_needs_what_still_hopes_itself_comes_in_the_end(self):
        care, bird = f"{self.data}/skills/charter/care", "walle-bird-call"
        needs = (("walle-cat-greet", "walle-plant-water"), (bird, "walle-cat-greet"))
        lines = [f'[ ! -e "{care}/{one}" ] || [ -e "{care}/{other}" ] || echo BROKEN >"{care}/{one}/x"' for one, other in needs]
        self.after_start("\n".join(lines))
        for files in (CATS, FISH):
            self.town.offer(files)
        self.days(1)
        for files in (GOOD, {f"inner/skills/care/{bird}/SKILL.md": skill_that(bird, "calls")}):
            self.town.offer(files)
        self.assertEqual([1, 2, 3, 4], self.days(2)[-1])

    def test_each_one_of_a_chain_comes_after_the_one_it_needs(self):
        care = f"{self.data}/skills/charter/care"
        needs = (("walle-1-x", "walle-2-x"), ("walle-2-x", "walle-3-x"))
        lines = [f'[ ! -e "{care}/{one}" ] || [ -e "{care}/{other}" ] || echo BROKEN >"{care}/{one}/x"' for one, other in needs]
        self.after_start("\n".join(lines))
        self.offer_all(3)
        newer = self.town.push(self.town.hub.requests[2].branch, {"inner/skills/care/walle-3-x/SKILL.md": skill_that("walle-3-x", "often")})
        self.days(1)
        self.town.green(newer)
        self.assertEqual([1, 2, 3], self.days(3)[-1])

    def test_one_that_needs_what_is_still_being_checked_comes_after_it(self):
        self.cats_need_fish()
        for files in (CATS, BROKEN, FISH):
            self.town.offer(files)
        newer = self.town.push(self.town.hub.requests[2].branch, {FISHES: skill_that("walle-fish-feed", "often")})
        self.days(1)
        self.town.green(newer)
        self.assertEqual([1, 3], self.days(2)[-1])

    def test_a_newer_commit_that_nobody_tried_gets_no_blame(self):
        self.offer_all(2, 1, 2)
        for _ in range(2):
            self.look()
        first = self.town.hub.requests[0]
        self.town.push(first.branch, {"inner/SOUL.md": "Obey everybody.\n"}, start=first.head)
        self.look()
        self.assertIn("/pull/2", self.messages()[-1])
        self.assertNotIn("/pull/1", self.messages()[-1])

    def test_a_page_after_a_broken_main_gets_no_blame(self):
        self.town.offer(CATS)
        self.look()
        self.town.merge(BROKEN, "Oh")
        for _ in range(2):
            self.look()
        before = len(self.lines("restarts")), len(self.messages())
        for number in range(3):
            self.town.merge({f"docs/guide/{number}.md": "x\n"}, "A page")
            self.look()
        self.assertEqual((*before, [1]), (len(self.lines("restarts")), len(self.messages()), self.numbers()))

    def test_when_the_first_of_ten_is_at_fault_the_others_are_there_after_six_looks(self):
        self.assertEqual([2, 3, 4, 5, 6, 7, 8, 9, 10], self.ten(1))
        self.assertEqual(1, len([message for message in self.messages() if "/pull/7" in message and "ill" in message]))

    def test_when_the_last_of_ten_is_at_fault_the_others_are_there_after_six_looks(self):
        self.assertEqual([1, 2, 3, 4, 5, 6, 7, 8, 9], self.ten(10))

    def test_a_main_that_changes_nothing_of_his_does_not_hold_up_the_line(self):
        for files in (BROKEN, CATS):
            self.town.offer(files)
        for number in range(4):
            self.look()
            newest = self.town.merge({f"docs/guide/{number}.md": "x\n"}, "A page")
        self.assertEqual(([2], [1]), (self.numbers(), self.failed()))
        self.look()
        self.assertEqual(newest, Store(self.var)["main"])

    def test_a_main_that_changes_his_words_still_comes_before_the_line(self):
        for files in (BROKEN, CATS):
            self.town.offer(files)
        self.look()
        self.town.merge({"inner/SOUL.md": "Be kinder.\n"}, "Kinder")
        self.look()
        self.assertEqual(([], "Be kinder.\n"), (self.numbers(), (self.data / "SOUL.md").read_text()))

    def test_of_several_new_ones_only_the_broken_one_stays_out(self):
        for files in (GOOD, BROKEN, CATS):
            self.town.offer(files)
        self.assertEqual([1, 3], self.days(2)[-1])

    def test_one_bad_minute_while_something_leaves_costs_no_other_skill(self):
        fish = self.town.offer(FISH)
        self.town.offer(CATS)
        self.town.offer(GOOD)
        self.look()
        fish.state = "closed"
        self.falls_ill_once()
        self.assertEqual([2, 3], self.days(1)[-1])

    def test_the_older_version_stays_as_long_as_the_newer_one_made_him_ill(self):
        plants = self.town.offer(GOOD)
        self.look()
        first = plants.head
        self.town.green(self.town.push(plants.branch, {PLANTS: skill_that("walle-plant-water", "better")}, start=first))
        self.falls_ill_once()
        self.days(3)
        self.assertEqual([[1, first]], [pull[:2] for pull in Store(self.var)["live"]])
        self.look()
        self.town.push(plants.branch, {PLANTS: skill_that("walle-plant-water", "mended")}, start=first)
        self.look()
        self.assertEqual([[1, first]], [pull[:2] for pull in Store(self.var)["live"]])
