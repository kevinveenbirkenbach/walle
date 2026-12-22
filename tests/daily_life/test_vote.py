import subprocess
import sys
import unittest

from . import HOME
from .case import ProgramCase

VOTERS = 12


class TestVote(ProgramCase):
    def test_one_vote_per_person_and_the_second_replaces_the_first(self):
        self.works("vote", "start", "film", "Metropolis", "Nosferatu")
        self.works("vote", "add", "Nick", "Metropolis")
        self.works("vote", "add", "nick", "2")
        self.works("vote", "add", "Robin", "nosferatu")
        self.assertRegex(self.works("vote", "count"), r"Nosferatu 2.*Metropolis 0")

    def test_the_count_names_nobody(self):
        self.works("vote", "start", "food", "Soup", "Pizza")
        self.works("vote", "add", "Nick", "Soup")
        self.assertNotIn("nick", (self.works("vote", "count") + self.works("vote", "end")).casefold())

    def test_the_end_forgets_everything(self):
        self.works("vote", "start", "food", "Soup", "Pizza")
        self.works("vote", "add", "Nick", "Pizza")
        self.assertIn("Pizza", self.works("vote", "end"))
        for step in (("count",), ("end",), ("add", "Nick", "Soup")):
            self.fails("vote", *step)
        kept = "".join(path.read_text(encoding="utf-8") for path in (self.cloud.config.parent / "state").iterdir())
        self.assertNotIn("nick", kept)

    def test_a_running_vote_is_not_overwritten(self):
        self.works("vote", "start", "film", "Metropolis", "Nosferatu")
        self.works("vote", "add", "Nick", "Metropolis")
        self.fails("vote", "start", "food", "Soup", "Pizza")
        self.assertIn("Metropolis 1", self.works("vote", "count"))

    def test_wrong_input_changes_nothing(self):
        self.fails("vote", "start", "film", "Metropolis")
        self.fails("vote", "start", "film", "Metropolis", "metropolis")
        self.works("vote", "start", "film", "Metropolis", "Nosferatu")
        for choice in ("3", "0", "Alien"):
            self.fails("vote", "add", "Nick", choice)
        self.fails("vote", "add", " ", "1")
        self.assertRegex(self.works("vote", "count"), r"Metropolis 0.*Nosferatu 0")

    def test_votes_at_the_same_moment_all_count(self):
        self.works("vote", "start", "film", "Metropolis", "Nosferatu")
        command = [sys.executable, "-m", "daily_life", "--config", str(self.cloud.config), "vote", "add"]
        running = [subprocess.Popen([*command, f"voter{number}", "1"], cwd=HOME / "daily-life", stdout=subprocess.DEVNULL) for number in range(VOTERS)]
        self.assertEqual([0] * VOTERS, [process.wait() for process in running])
        self.assertIn(f"Metropolis {VOTERS}", self.works("vote", "count"))


if __name__ == "__main__":
    unittest.main()
