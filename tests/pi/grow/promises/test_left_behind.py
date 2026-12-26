from unittest import mock

from walle_grow.git import Git
from walle_guard.box import BoxError
from walle_guard.control import ControlError, show, turn_off, turn_on
from walle_guard.store import Store

from tests.pi.grow.guard._house import GOOD, HouseTest


class LeftBehind(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()
        self.change = self.town.offer(GOOD)
        self.look()
        self.assertNotEqual(self.town.first, self.loaded())

    def test_a_lock_that_a_power_cut_left_in_the_box_stops_neither_grow_off_nor_a_look(self):
        for place in ("index.lock", "config.lock", "shallow.lock", "held.git/config.lock", "held.git/refs/heads/main.lock"):
            for wish in ("off", "look"):
                with self.subTest(f"{wish} {place}"):
                    (self.data / "charter/.git" / place).touch()
                    self.change.state = "closed"
                    turn_off(self.guard()) if wish == "off" else self.look()
                    self.assertEqual(self.town.first, self.loaded())
                    self.change.state = "open"
                    turn_on(self.guard(), "")
                    self.look()

    def test_when_he_does_not_start_again_nobody_says_that_he_is_back(self):
        guard = self.guard()
        with mock.patch.object(guard.world.box, "restart", side_effect=BoxError("docker restart in the box ended with status 1")):
            self.assertRaises(ControlError, turn_off, guard)
        store = Store(self.var)
        self.assertEqual((1, True, True), (len(store["live"]), bool(store["off"]), bool(store["why"])))
        self.assertIn("/pull/1", show(self.guard()))
        turn_off(self.guard())
        self.assertEqual((self.town.first, []), (self.loaded(), Store(self.var)["live"]))

    def test_grow_off_works_when_a_broken_disk_took_the_memory(self):
        for left in ("", "{", '{"off": 0'):
            with self.subTest(left):
                Store(self.var).path.write_text(left)
                turn_off(self.guard())
                self.assertEqual((self.town.first, []), (self.loaded(), Store(self.var)["live"]))
                turn_on(self.guard(), "matrix")
                self.look()

    def test_a_store_that_was_cut_off_while_a_new_one_took_its_place_is_still_there(self):
        held = self.git.text("rev-parse", "refs/walle/good")
        self.git.folder.rename(f"{self.git.folder}.old")
        self.assertEqual(held, Git(self.git.folder).text("rev-parse", "refs/walle/good"))
