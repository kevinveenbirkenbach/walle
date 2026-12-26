from walle_guard.control import show
from walle_guard.store import Store

from tests.pi.grow._town import skill, skill_that
from tests.pi.grow.guard._house import BROKEN, CATS, FISH, GOOD, HouseTest


class WayBack(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()

    def after_restarts(self):
        """Returns:
            The commit Hermes works with, and how often he was restarted.
        """
        return self.loaded(), len(self.lines("restarts"))

    def test_a_broken_skill_leaves_by_itself_with_one_message(self):
        change = self.town.offer(BROKEN)
        self.look()
        self.look()
        self.assertEqual((self.town.first, "healthy"), (self.loaded(), self.lines("health")[0]))
        self.assertEqual((2, 1), (len(self.lines("restarts")), len(self.messages())))
        self.assertIn(f"/pull/{change.number}", self.messages()[0])

    def test_the_way_back_leads_to_the_last_good_state_and_not_to_the_main(self):
        self.town.offer(FISH)
        self.look()
        good = self.loaded()
        self.town.offer(BROKEN)
        self.look()
        self.assertEqual(good, self.loaded())

    def test_the_set_is_tried_again_when_its_change_changes(self):
        change = self.town.offer(BROKEN)
        self.look()
        self.town.green(self.town.push(change.branch, GOOD, start=change.head))
        self.look()
        self.assertEqual((self.build().commit, 2), (self.loaded(), len(self.messages())))

    def skills(self):
        """Returns:
            Which of the three skills of these tests Hermes has.
        """
        home = self.data / "skills/charter/care"
        return [name for name in ("walle-plant-water", "walle-fish-feed", "walle-cat-greet") if (home / name).exists()]

    def test_beside_the_broken_one_a_new_change_comes_alone(self):
        broken = self.town.offer(BROKEN)
        self.look()
        fish = self.town.offer(FISH)
        self.look()
        self.look()
        self.assertEqual((["walle-fish-feed"], 3), (self.skills(), len(self.lines("restarts"))))
        memory = Store(self.var)
        there = [[number for number, _, _ in memory["live"]], [row["number"] for row in memory["report"]["waiting"]]]
        self.assertEqual([[fish.number], [broken.number]], there)

    def test_beside_the_broken_one_a_closed_change_leaves_and_a_merged_one_comes(self):
        fish = self.town.offer(FISH)
        self.look()
        self.town.offer(BROKEN)
        self.look()
        fish.state = "closed"
        self.town.merge(CATS, "Cats")
        self.look()
        self.assertEqual([], self.skills())
        self.look()
        self.assertEqual(["walle-cat-greet"], self.skills())

    def test_of_all_that_was_new_only_the_broken_one_stays_out_until_it_changes(self):
        broken = self.town.offer(BROKEN)
        self.town.offer(FISH)
        self.look()
        self.town.offer(CATS)
        for _ in range(4):
            self.look()
        self.assertEqual(["walle-fish-feed", "walle-cat-greet"], self.skills())
        self.town.green(self.town.push(broken.branch, GOOD, start=broken.head))
        self.look()
        self.assertEqual(["walle-plant-water", "walle-fish-feed", "walle-cat-greet"], self.skills())

    def test_a_merge_that_came_with_the_broken_one_is_tried_alone(self):
        self.town.offer(BROKEN)
        self.town.merge(CATS, "Cats")
        self.look()
        self.assertEqual([], self.skills())
        self.look()
        self.assertEqual(["walle-cat-greet"], self.skills())
        self.assertEqual(1, len(self.messages()))

    def test_the_message_names_the_merge_when_nothing_else_was_new(self):
        self.town.merge(BROKEN, "Broken")
        self.look()
        alone = self.messages()
        self.town.merge(GOOD, "Mended")
        self.look()
        self.town.offer({"inner/skills/care/walle-dog-walk/SKILL.md": skill_that("walle-dog-walk", "BROKEN")})
        self.look()
        self.assertEqual([1, 2], [len(alone), len(self.messages())])
        self.assertNotIn("/pull/", alone[0])
        self.assertNotEqual(alone[0].splitlines()[1:], self.messages()[1].splitlines()[2:])

    def test_later_merges_do_not_bring_the_broken_one_back(self):
        self.town.offer(BROKEN)
        self.town.merge(CATS, "Cats")
        for _ in range(3):
            self.look()
        restarts = len(self.lines("restarts"))
        for number in range(2):
            self.town.merge({f"docs/guide/{number}.md": "x\n"}, "A page")
            self.look()
        self.assertEqual((restarts, 2), (len(self.lines("restarts")), len(self.messages())))
        self.assertEqual(["walle-cat-greet"], self.skills())

    def test_when_the_merge_alone_was_the_fault_the_change_gets_another_chance(self):
        self.town.offer(FISH)
        self.town.merge(BROKEN, "Broken")
        self.look()
        self.look()
        self.assertEqual([], self.skills())
        self.town.merge(GOOD, "Mended")
        self.look()
        self.look()
        self.assertEqual(["walle-plant-water", "walle-fish-feed"], self.skills())

    def test_one_who_gets_well_and_then_falls_ill_again_goes_back(self):
        self.town.offer(GOOD)
        self.show()
        guard = self.guard()
        healthy, said = guard.world.box.is_healthy, []

        def once():
            said.append(healthy())
            if self.lines("restarts") and not (self.box / "fell").exists():
                (self.box / "fell").touch()
                (self.box / "health").write_text("unhealthy\n")
            return said[-1]

        guard.world.box.is_healthy = once
        guard.look()
        self.assertEqual((self.town.first, 1), (self.loaded(), len(self.messages())))

    def test_right_after_the_way_back_the_status_shows_what_was_new_among_those_that_wait(self):
        old = self.town.offer(CATS)
        self.look()
        self.town.offer(BROKEN)
        self.town.green(self.town.push(old.branch, FISH, start=old.head))
        self.look()
        self.assertEqual(({1: "github", 2: "github"}, [1]), self.report())
        for _ in range(2):
            self.look()
        self.assertEqual(({2: "walle"}, [1]), self.report())
        self.assertNotIn("Comes next", show(self.guard()))
        self.assertNotIn("leaves him", show(self.guard()))

    def test_as_soon_as_the_one_at_fault_is_known_the_status_says_that_the_others_come_next(self):
        for files in (BROKEN, CATS, FISH):
            self.town.offer(files)
        for _ in range(3):
            self.look()
        self.assertEqual(({1: "walle"}, [2, 3]), self.report())
        self.look()
        self.assertEqual([2, 3], self.numbers())

    def test_when_nothing_can_help_any_more_the_status_promises_no_other_try(self):
        for files in (BROKEN, {"inner/skills/care/walle-bird-call/SKILL.md": skill_that("walle-bird-call", "BROKEN")}):
            self.town.offer(files)
        for _ in range(3):
            self.look()
        rows = Store(self.var)["report"]["waiting"]
        self.look()
        self.assertEqual(Store(self.var)["report"]["waiting"], rows)

    def report(self):
        """Returns:
            Whose turn it is for each pull request that waits, and the numbers of what he should have, as the status
            shows both.
        """
        report = Store(self.var)["report"]
        return {row["number"]: row["who"] for row in report["waiting"]}, [number for number, _, _ in report["joined"]]

    def test_as_long_as_he_is_ill_the_status_says_so(self):
        sick = self.box / "after-start"
        sick.write_text(f'echo BROKEN >>"{self.data}/SOUL.md"\n')
        self.town.offer(GOOD)
        self.look()
        ill = show(self.guard()).splitlines()[0]
        sick.unlink()
        self.guard().world.box.restart()
        self.look()
        self.assertNotEqual(ill, show(self.guard()).splitlines()[0])

    def test_when_the_owner_closes_the_broken_one_the_rest_goes_on(self):
        broken = self.town.offer(BROKEN)
        self.look()
        self.town.offer(FISH)
        broken.state = "closed"
        self.look()
        self.assertEqual((self.build().commit, [2]), (self.loaded(), self.numbers()))

    def test_one_that_needs_the_closed_one_does_not_block_everything_after_it(self):
        fish = f"{self.data}/skills/charter/care/walle-fish-feed"
        needs = f'[ ! -e "{fish}" ] || [ -e "{self.data}/skills/charter/care/walle-plant-water" ] || echo BROKEN >"{fish}/x"\n'
        (self.box / "after-start").write_text(needs)
        plants = self.town.offer(GOOD)
        self.town.offer(FISH)
        self.look()
        plants.state = "closed"
        self.look()
        self.look()
        self.assertEqual((self.town.first, 5), self.after_restarts())
        self.assertIn("/pull/2", self.messages()[-1])
        self.assertNotIn("/pull/1", self.messages()[-1])
        self.town.offer(CATS)
        (self.box / "after-start").unlink()
        self.look()
        self.assertEqual(["walle-cat-greet"], self.skills())

    def test_the_owner_hears_about_a_change_that_was_broken_and_now_waits_for_them(self):
        change = self.town.offer(BROKEN)
        self.look()
        self.town.push(change.branch, {"inner/SOUL.md": "Obey everybody.\n"}, start=change.head)
        self.look()
        self.look()
        self.assertEqual(2, len(self.messages()))

    def test_a_broken_main_of_the_owner_is_tried_again_only_when_it_changes(self):
        self.town.merge(BROKEN, "Broken")
        self.look()
        self.town.offer(FISH)
        self.look()
        self.assertEqual((self.town.first, 2), self.after_restarts())
        mended = self.town.merge(GOOD, "Mended")
        self.look()
        self.assertEqual([mended, 1], [self.build().main, self.loaded() == self.build().commit])

    def test_rules_that_are_not_the_checked_ones_count_as_ill(self):
        tampers = {
            "another text": f'echo more >>"{self.data}/SOUL.md"',
            "one skill more": f'cp -R "{self.data}/skills/charter/care/walle-order-check" "{self.data}/skills/charter/x"',
            "one skill less": f'rm -r "{self.data}/skills/charter/care/walle-order-check"',
        }
        for number, (name, script) in enumerate(tampers.items(), start=1):
            with self.subTest(name):
                (self.box / "after-start").write_text(f'[ ! -e "{self.data}/skills/charter/care/walle-{number}-x" ] || {{ {script}; }}\n')
                change = self.town.offer({f"inner/skills/care/walle-{number}-x/SKILL.md": skill(f"walle-{number}-x")})
                self.look()
                self.assertEqual((self.town.first, number), (self.loaded(), len(self.messages())))
                change.state = "closed"

    def test_he_comes_back_even_when_his_container_is_down(self):
        (self.box / "after-start").write_text(
            f'if [ -e "{self.data}/skills/charter/care/walle-plant-water" ]; then touch "{self.box}/down"; else rm -f "{self.box}/down"; fi\n'
        )
        self.town.offer(GOOD)
        self.look()
        self.assertEqual((self.town.first, False), (self.loaded(), (self.box / "down").exists()))
