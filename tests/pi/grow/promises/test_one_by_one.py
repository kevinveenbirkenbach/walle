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
