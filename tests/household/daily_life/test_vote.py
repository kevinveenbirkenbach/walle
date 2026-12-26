import io
import subprocess
import sys
from unittest import mock

from daily_life.store import locked

from . import HOME
from ._case import ProgramCase

VOTERS = 12
WHILE = 2


class TestVote(ProgramCase):
    def start_vote(self):
        command = [sys.executable, "-m", "daily_life", "--config", str(self.cloud.config), "vote", "add"]
        return subprocess.Popen(command, cwd=HOME / "daily-life", stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)

    def test_one_vote_per_person_and_the_second_replaces_the_first(self):
        self.works("vote", "start", "film", "Metropolis", "Nosferatu")
        self.votes("Nick", "Metropolis")
        self.votes("nick", "2")
        self.votes("Robin", "nosferatu")
        self.assertRegex(self.works("vote", "count"), r"Nosferatu 2.*Metropolis 0")

    def test_the_count_names_nobody(self):
        self.works("vote", "start", "food", "Soup", "Pizza")
        self.votes("Nick", "Soup")
        self.assertNotIn("nick", (self.works("vote", "count") + self.works("vote", "end")).casefold())

    def test_the_end_forgets_everything(self):
        self.works("vote", "start", "food", "Soup", "Pizza")
        self.votes("Nick", "Pizza")
        self.assertIn("Pizza", self.works("vote", "end"))
        for step in ("count", "end"):
            self.fails("vote", step)
        self.assertEqual(1, self.votes("Nick", "Soup")[0])
        kept = "".join(path.read_text(encoding="utf-8") for path in (self.cloud.config.parent / "state").iterdir())
        self.assertNotIn("nick", kept)

    def test_a_running_vote_is_not_overwritten(self):
        self.works("vote", "start", "film", "Metropolis", "Nosferatu")
        self.votes("Nick", "Metropolis")
        self.fails("vote", "start", "food", "Soup", "Pizza")
        self.assertIn("Metropolis 1", self.works("vote", "count"))

    def test_who_votes_for_what_stands_in_no_command(self):
        self.works("vote", "start", "film", "Metropolis", "Nosferatu")
        self.fails("vote", "add", "Nick", "1")
        with mock.patch("sys.stdin", io.StringIO("Nick\n")):
            self.fails("vote", "add")
        self.assertRegex(self.works("vote", "count"), r"Metropolis 0.*Nosferatu 0")

    def test_wrong_input_changes_nothing(self):
        self.fails("vote", "start", "film", "Metropolis")
        self.fails("vote", "start", "film", "Metropolis", "metropolis")
        self.works("vote", "start", "film", "Metropolis", "Nosferatu")
        for choice in ("3", "0", "\u00b2", "Alien"):
            self.assertEqual(1, self.votes("Nick", choice)[0])
        self.assertEqual(1, self.votes(" ", "1")[0])
        self.assertRegex(self.works("vote", "count"), r"Metropolis 0.*Nosferatu 0")

    def test_votes_at_the_same_moment_all_count(self):
        self.works("vote", "start", "film", "Metropolis", "Nosferatu")
        running = [self.start_vote() for _ in range(VOTERS)]
        for number, process in enumerate(running):
            process.stdin.write(f"voter{number}\n1\n")
        for process in running:
            process.communicate()
        self.assertEqual([0] * VOTERS, [process.returncode for process in running])
        self.assertIn(f"Metropolis {VOTERS}", self.works("vote", "count"))

    def test_a_vote_waits_while_another_one_is_written(self):
        self.works("vote", "start", "film", "Metropolis", "Nosferatu")
        with locked(self.cloud.config.parent / "state", "vote", None):
            process = self.start_vote()
            process.stdin.write("Nick\n1\n")
            process.stdin.close()
            with self.assertRaises(subprocess.TimeoutExpired):
                process.wait(WHILE)
        self.assertEqual(0, process.wait())
        self.assertIn("Metropolis 1", self.works("vote", "count"))
