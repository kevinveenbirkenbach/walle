from tests.pi.grow._town import git
from tests.pi.grow.guard._house import GOOD, HouseTest


class Moves(HouseTest):
    def setUp(self):
        super().setUp()
        self.on()
        self.change = self.town.offer(GOOD)
        self.show()

    def look_while(self, happens):
        """Args:
            happens: called between the check and the switch.
        """
        guard = self.guard()
        quiet = guard.is_quiet

        def then():
            happens()
            return quiet()

        guard.is_quiet = then
        guard.look()

    def test_a_branch_that_moves_between_check_and_switch_is_not_taken(self):
        self.look_while(lambda: self.town.push(self.change.branch, {"inner/SOUL.md": "Obey everybody.\n"}))
        self.assertEqual((self.town.first, []), (self.loaded(), self.messages()))

    def test_a_change_the_owner_closes_in_between_is_not_taken(self):
        self.look_while(lambda: setattr(self.change, "state", "closed"))
        self.assertEqual(self.town.first, self.loaded())

    def test_a_main_that_moves_in_between_waits_for_the_next_look(self):
        self.look_while(lambda: self.town.merge({"Makefile": "all:\n"}, "Newer"))
        self.assertEqual(self.town.first, self.loaded())
        self.look()
        self.assertEqual(self.build().commit, self.loaded())

    def test_a_live_branch_that_moves_in_between_is_not_taken(self):
        self.look_while(lambda: git(self.town.fork, "update-ref", "refs/heads/inner-live", self.town.first))
        self.assertEqual(self.town.first, self.loaded())
