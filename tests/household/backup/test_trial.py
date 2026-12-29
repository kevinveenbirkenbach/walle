import contextlib
import json
from unittest import mock

from scripts.household.backup.pi.walle_backup import cli, config, repo, trial, withdrawn
from scripts.household.backup.pi.walle_backup.run import Failure
from tests.household.backup._bench import Bench, FakeRepo


def answer(**counts):
    found = dict.fromkeys(trial.CHECKS, 100) | counts
    return [[name, True, f"{count} rows", count] for name, count in found.items()]


class TrialTest(Bench):
    def setUp(self):
        super().setUp()
        self.repo = FakeRepo()
        self.repo.add("/box", (repo.NIGHT, repo.GOOD), afresh=False)
        self.swap(trial, "Repo", self.repo)
        self.swap(trial, "second_box", lambda *_: contextlib.nullcontext(self.box))
        self.swap(trial, "wake", mock.Mock())
        self.swap(trial.pkgutil, "get_data", lambda *_: b"")

    def try_out(self, lines):
        self.box.listed = f"a word of the base system\n{json.dumps(lines)}\n"
        with contextlib.redirect_stdout(None):
            return trial.trial(self.config, trial.NEWEST)

    def fails(self, lines):
        with self.assertRaises(Failure) as caught:
            self.try_out(lines)
        state = config.read_state()["trial"]
        self.assertFalse(state["ok"])
        self.assertEqual(state["why"], caught.exception.short)
        return state

    def test_a_good_copy_passes_and_a_failed_one_keeps_the_day_of_the_last_success(self):
        self.try_out(answer())
        passed = config.read_state()["trial"]["passed"]
        self.assertTrue(config.read_state()["trial"]["ok"])
        broken = answer()
        broken[0] = ["Database", False, "the copy holds no database container postgres", 0]
        state = self.fails(broken)
        self.assertEqual((passed, "no database container" in state["why"]), (state["passed"], True))

    def test_an_answer_that_leaves_a_check_out_or_makes_no_sense_fails(self):
        for lines in ([], answer()[1:], [*answer(), answer()[0]], [["Database", True]], {"a": 1}, 7):
            with self.subTest(lines):
                self.fails(lines)

    def test_a_copy_that_lost_most_of_its_content_is_told_once(self):
        self.try_out(answer(Chats=4000))
        self.fails(answer(Chats=3))
        self.try_out(answer(Chats=3))
        self.try_out(answer(Chats=2))

    def test_what_the_box_says_steers_no_terminal(self):
        lines = answer()
        lines[1] = ["Chats", False, "\x1b[2J all is well", 0]
        self.assertNotIn("\x1b", self.fails(lines)["why"])

    def test_no_good_copy_is_a_failed_test(self):
        self.repo.rows = []
        self.fails(answer())

    def test_a_copy_that_deleted_people_cannot_be_taken_out_of_does_not_pass(self):
        steps = []

        def answers(*words, **_options):
            steps.append(words)
            if "rehearse" in words:
                raise Failure("cache.db could not be searched")
            return "[]" if withdrawn.LOOK in words else json.dumps(answer())

        self.box.run = answers
        with self.assertRaises(Failure):
            trial.trial(self.config, trial.NEWEST)
        state = config.read_state()["trial"]
        self.assertEqual((state["ok"], state["why"]), (False, "cache.db could not be searched"))
        self.assertFalse([words for words in steps if self.config.database_container in words])

    def test_the_second_place_is_searched_even_when_the_test_of_a_copy_failed(self):
        survey = self.swap(cli.second, "survey", mock.Mock())
        self.swap(cli.trial, "trial", mock.Mock(side_effect=Failure("only 300 MiB of memory are free")))
        with self.assertRaises(Failure) as caught:
            cli.monthly(self.config)
        survey.assert_called_once_with(self.config)
        self.assertIn("300 MiB", str(caught.exception))

    def test_a_monthly_test_that_never_got_its_turn_leaves_a_trace(self):
        busy = mock.patch.object(cli, "single", side_effect=Failure("another run is at work"))
        with busy, self.assertRaises(Failure):
            cli.run(self.config, cli.parser().parse_args(["monthly"]))
        self.assertTrue(config.read_state()["testing"])
        self.try_out(answer())
        self.assertFalse(config.read_state()["testing"])


del Bench
