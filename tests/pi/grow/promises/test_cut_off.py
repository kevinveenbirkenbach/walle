import contextlib
import os
import time
from unittest import mock

from walle_grow.git import Git
from walle_guard.control import show, turn_off, turn_on
from walle_guard.store import Store

from tests.pi.grow.guard._house import BROKEN, CATS, FISH, GOOD, HouseTest


class CutOff(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()

    def cut_off(self, after):
        """Args:
            after: whether the power fails after the restart in place of before it.
        """
        self.show()
        guard = self.guard()
        restart = guard.world.box.restart

        def power_cut():
            if after:
                restart()
            raise KeyboardInterrupt

        guard.world.box.restart = power_cut
        self.assertRaises(KeyboardInterrupt, guard.look)

    def test_what_the_owner_closed_meanwhile_does_not_come(self):
        for after in (False, True):
            with self.subTest(after=after):
                change = self.town.offer(GOOD, branch=f"feature/plants-{after}")
                self.cut_off(after)
                change.state = "closed"
                self.look()
                self.guard().world.box.restart()
                self.assertEqual((self.town.first, []), (self.loaded(), self.messages()))
                self.town.hub.requests.clear()

    def test_a_newer_commit_takes_the_place_of_the_one_that_was_cut_off(self):
        change = self.town.offer(GOOD)
        self.cut_off(True)
        self.town.green(self.town.push(change.branch, CATS, start=change.head))
        self.look()
        self.assertEqual((self.build().commit, 1), (self.loaded(), len(self.messages())))

    def test_without_an_answer_of_github_there_is_only_the_way_back(self):
        self.town.offer(GOOD)
        self.cut_off(True)
        self.town.hub.status = 403
        self.guard().look()
        self.assertEqual((self.town.first, None, []), (self.loaded(), Store(self.var)["trial"], Store(self.var)["failed"]))
        self.town.hub.status = 200
        self.guard().look()
        self.assertEqual((self.build().commit, 1), (self.loaded(), len(self.messages())))

    def test_while_he_answers_somebody_the_way_back_is_ready_for_every_other_start(self):
        change = self.town.offer(GOOD)
        self.cut_off(False)
        change.state = "closed"
        self.busy(1, "running")
        self.look()
        self.assertEqual([], self.lines("restarts"))
        self.guard().world.box.restart()
        self.assertEqual(self.town.first, self.loaded())

    def test_one_that_only_took_away_and_makes_him_ill_ends_also_when_a_page_came_meanwhile(self):
        care = f"{self.data}/skills/charter/care"
        self.after_start(f'[ ! -e "{care}/walle-cat-greet" ] || [ -e "{care}/walle-fish-feed" ] || echo BROKEN >"{care}/walle-cat-greet/x"')
        fish = self.town.offer(FISH)
        self.town.offer(CATS)
        self.look()
        fish.state = "closed"
        self.show()
        guard = self.guard()
        with mock.patch.object(guard.trial, "is_well", side_effect=KeyboardInterrupt):
            self.assertRaises(KeyboardInterrupt, guard.look)
        self.assertFalse(self.guard().world.box.is_healthy())
        self.town.merge({"docs/guide/fish.md": "x\n"}, "A page")
        self.look()
        self.assertTrue(self.guard().world.box.is_healthy())
        self.assertIsNone(Store(self.var)["trial"])

    def test_one_that_only_took_away_goes_on_without_github(self):
        fish = self.town.offer(FISH)
        self.town.offer(GOOD)
        self.look()
        fish.state = "closed"
        self.cut_off(False)
        self.town.hub.status = 403
        self.guard().look()
        self.assertEqual([2], [number for number, _, _ in Store(self.var)["live"]])
        self.town.hub.status = 200
        self.assertEqual(self.build().commit, self.loaded())

    def test_a_disk_that_is_full_since_the_restart_does_not_keep_him_from_going_back(self):
        self.town.offer(BROKEN)
        self.show()
        guard, disk = self.guard(), contextlib.ExitStack()
        restart = guard.world.box.restart

        def fills():
            guard.world.box.restart = restart
            restart()
            disk.enter_context(self.full_disk())

        guard.world.box.restart = fills
        with disk:
            self.assertRaises(OSError, guard.look)
            self.assertEqual((self.town.first, "healthy"), (self.loaded(), self.lines("health")[0]))
        self.look()
        self.assertEqual((self.town.first, None, 1), (self.loaded(), Store(self.var)["trial"], len(self.messages())))

    def test_the_way_back_that_was_cut_off_waits_for_a_deploy(self):
        self.town.offer(BROKEN)
        self.show()
        guard = self.guard()
        with mock.patch.object(guard.world.box, "restart", side_effect=[None, KeyboardInterrupt]):
            self.assertRaises(KeyboardInterrupt, guard.look)
        self.assertTrue(Store(self.var)["trial"]["back"])
        (self.box / "sign").write_text("a deploy\n")
        self.guard().look()
        self.assertEqual([], self.lines("restarts"))
        (self.box / "sign").unlink()
        self.guard().look()
        self.assertEqual((1, None), (len(self.lines("restarts")), Store(self.var)["trial"]))

    def test_a_switch_that_did_not_count_costs_no_rest(self):
        self.settings["rest_seconds"] = 21600
        Store(self.var).keep(switched=0)
        change = self.town.offer(GOOD)
        self.cut_off(True)
        change.state = "closed"
        self.town.offer(FISH)
        self.look()
        self.assertEqual([2], [number for number, _, _ in Store(self.var)["live"]])

    def test_after_every_step_of_a_switch_make_grow_off_brings_him_back(self):
        steps = ("raise_sign", "take", "restart", "is_healthy", "rules", "lower_sign")
        for number, step in enumerate(steps):
            with self.subTest(step):
                self.town.offer({f"inner/skills/care/walle-{number}-x/SKILL.md": f"---\nname: walle-{number}-x\ndescription: x\n---\n"})
                self.show()
                guard = self.guard()
                with mock.patch.object(guard.world.box, step, side_effect=KeyboardInterrupt):
                    self.assertRaises(KeyboardInterrupt, guard.look)
                self.comes_home()

    def comes_home(self):
        """Returns:
            Nothing. make grow-off brings him back to the owner's main, and make grow-on starts it again.
        """
        turn_off(self.guard())
        self.assertEqual((self.town.first, ""), (self.loaded(), self.guard().world.box.holds()))
        turn_on(self.guard(), "")

    def test_after_every_step_of_make_grow_off_the_next_one_brings_him_back(self):
        for step in ("raise_sign", "take", "restart", "rules", "lower_sign", "release", "job"):
            with self.subTest(step):
                self.town.offer(GOOD)
                self.look()
                self.assertNotEqual(self.town.first, self.loaded())
                guard = self.guard()
                with mock.patch.object(guard.world.box, step, side_effect=KeyboardInterrupt):
                    self.assertRaises(KeyboardInterrupt, turn_off, guard)
                self.guard().look()
                self.comes_home()

    def test_the_page_names_a_look_that_was_cut_off_until_one_reached_its_end(self):
        self.town.offer(GOOD)
        self.cut_off(False)
        guard = self.guard()
        torn, began = show(guard).splitlines(), guard.store["begun"]
        guard.store.keep(begun=0)
        self.assertGreater(len(torn), len(show(guard).splitlines()))
        guard.store.keep(begun=began)
        guard.look()
        self.assertEqual(0, Store(self.var)["begun"])

    def test_a_lock_that_git_left_behind_goes_away_once_no_run_can_hold_it(self):
        young, old = (self.git.folder / name for name in ("packed-refs.lock", "refs/walle/good.lock"))
        for lock in (young, old):
            lock.write_text("")
        os.utime(old, times=(time.time() - 3600,) * 2)
        Git(self.git.folder)
        self.assertEqual((True, False), (young.exists(), old.exists()))
