import subprocess
import threading
import time
from unittest import mock

from walle_grow.git import Git
from walle_guard.box import BoxError
from walle_guard.control import ControlError, show, turn_off, turn_on
from walle_guard.store import Store

from tests.pi.grow._town import git
from tests.pi.grow.guard._house import CATS, GOOD, HouseTest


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

    def works(self):
        """Returns:
            A git that notes a new file in the clone of his loader. It holds its lock until nobody tells it more.
        """
        clone = self.data / "charter"
        soul = git(clone / ".git", "rev-parse", "HEAD:inner/SOUL.md")
        busy = subprocess.Popen(["git", "-C", str(clone), "update-index", "--index-info"], stdin=subprocess.PIPE)
        self.addCleanup(busy.communicate)
        busy.stdin.write(f"100644 {soul}\tnew.md\n".encode())
        while not (clone / ".git/index.lock").exists():
            time.sleep(0.01)
        return busy

    def test_the_lock_of_a_git_that_still_works_stays_and_grow_off_waits_for_its_end(self):
        busy = self.works()
        with mock.patch("walle_guard.box.REST_SECONDS", 0):
            self.assertRaisesRegex(ControlError, "a git still works", turn_off, self.guard())
        busy.communicate()
        self.assertEqual(0, busy.returncode)
        turn_off(self.guard())
        self.assertEqual((self.town.first, ""), (self.loaded(), self.guard().world.box.holds()))

    def test_a_git_that_ends_in_time_does_not_stop_a_no(self):
        busy = self.works()
        self.change.state = "closed"
        with mock.patch("walle_guard.box.REST_SECONDS", 20):
            ends = threading.Timer(1, busy.communicate)
            ends.start()
            self.look()
            ends.join()
        self.assertEqual((0, self.town.first), (busy.returncode, self.loaded()))

    def test_a_git_that_hangs_ends_with_hermes_and_he_still_goes_back(self):
        busy = self.works()
        self.after_start(f"kill -9 {busy.pid} 2>/dev/null || true")
        with mock.patch("walle_guard.box.REST_SECONDS", 0):
            turn_off(self.guard())
        self.assertEqual((self.town.first, ""), (self.loaded(), self.guard().world.box.holds()))

    def test_a_git_that_hangs_outside_of_hermes_holds_up_a_no_only_for_a_while(self):
        self.works()
        self.change.state = "closed"
        with mock.patch("walle_guard.box.REST_SECONDS", 0):
            self.look()
            self.assertNotEqual(self.town.first, self.loaded())
            time.sleep(2)
            with mock.patch("walle_guard.box.HANG_SECONDS", 2):
                self.look()
        self.assertEqual(self.town.first, self.loaded())

    def test_a_git_that_hangs_in_hermes_does_not_hold_up_a_no_after_a_switch_that_was_cut_off(self):
        self.town.offer(CATS)
        self.show()
        guard = self.guard()
        with mock.patch.object(guard.trial, "is_well", side_effect=KeyboardInterrupt):
            self.assertRaises(KeyboardInterrupt, guard.look)
        self.after_start(f"kill -9 {self.works().pid} 2>/dev/null || true")
        self.town.hub.requests[1].state = "closed"
        with mock.patch("walle_guard.box.REST_SECONDS", 0):
            self.look()
        self.assertEqual(([1], None), (self.numbers(), Store(self.var)["trial"]))
        self.assertFalse((self.data / "skills/charter/care/walle-cat-greet").exists())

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
