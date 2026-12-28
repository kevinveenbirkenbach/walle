import io
import json
import shlex
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import choice_offer
import matrix_room
import minute_gate
import notebook

from ._support import ANN, BOB, ME, ONE, ROUTE, TWO, WORDS, ChoiceCase

UNREADABLE = {"wakeAgent": True, "incident": "answers_unreadable"}


class VoteTest(ChoiceCase):
    def test_own_emojis_and_those_of_others_never_wake(self):
        question = self.asked()
        self.server.react(BOB, question, ONE)
        self.assertEqual([self.watch(), self.watch()], [minute_gate.QUIET] * 2)

    def test_an_answer_wakes_once(self):
        question = self.asked()
        self.server.react(ANN, question, "2\u20e3")
        report = self.watch()
        self.assertEqual((report["answers"][0]["emojis"], report["answers"][0]["lines"]), ([TWO], [f"{TWO} Black"]))
        self.assertEqual(self.watch(), minute_gate.QUIET)

    def test_an_answer_on_a_later_page_counts(self):
        question = self.asked()
        for number in range(7):
            self.server.react(f"@guest{number}:example.org", question, ONE)
        self.server.react(ANN, question, WORDS)
        self.assertEqual(self.told(), [("own_words", [WORDS])])

    def test_other_emojis_are_no_choice(self):
        self.server.react(ANN, self.asked(), "\U0001f44d")
        self.assertEqual([self.told(), self.told()], [[], []])

    def test_two_answers_are_told_as_a_conflict_at_the_second_look(self):
        question = self.asked()
        for emoji in (ONE, TWO):
            self.server.react(ANN, question, emoji)
        self.assertEqual([self.told() for _ in range(3)], [[], [("conflict", [ONE, TWO])], []])

    def test_a_change_of_mind_wakes_with_the_new_answer_only(self):
        question = self.asked()
        first = self.server.react(ANN, question, ONE)
        self.assertEqual(self.told(), [("chosen", [ONE])])
        self.server.redact(first)
        self.assertEqual(self.told(), [])
        self.server.react(ANN, question, TWO)
        self.assertEqual([self.told(), self.told()], [[("chosen", [TWO])], []])

    def test_an_answer_that_was_taken_back_is_told(self):
        first = self.server.react(ANN, self.asked(), ONE)
        self.told()
        self.server.redact(first)
        self.assertEqual([self.told() for _ in range(3)], [[], [("open", [])], []])

    def test_an_edited_or_removed_question_ends(self):
        for status in ("edited", "gone"):
            with self.subTest(status):
                question = self.asked()
                self.server.react(ANN, question, ONE)
                self.server.edit(ME, question) if status == "edited" else self.server.redact(question)
                self.assertEqual([self.told(), self.told()], [[(status, [])], []])

    def test_the_edit_of_somebody_else_changes_nothing(self):
        question = self.asked()
        self.server.edit(BOB, question)
        self.server.react(ANN, question, ONE)
        self.assertEqual(self.told(), [("chosen", [ONE])])


class GateTest(ChoiceCase):
    def test_without_a_question_the_route_is_not_used(self):
        self.assertEqual(self.watch(), minute_gate.QUIET)
        self.assertEqual((self.commands, self.server.reads), ([], []))

    def test_the_route_gets_one_fixed_command_without_the_key(self):
        self.asked()
        self.watch()
        self.assertEqual(self.commands, [[*ROUTE, minute_gate.LOOK]])
        *_, program, word = shlex.split(minute_gate.LOOK)
        self.assertEqual((Path(program).name, word), (Path(choice_offer.__file__).name, "watch"))

    def test_a_closed_question_is_not_followed(self):
        question = self.asked()
        name = choice_offer.show(self.home)["questions"][0]["id"]
        choice_offer.close(self.home, name)
        self.server.react(ANN, question, ONE)
        self.assertEqual(self.told(), [])

    def test_an_old_question_ends(self):
        self.asked()
        self.now += 8 * choice_offer.DAY
        self.assertEqual([self.told(), self.told()], [[("expired", [])], []])

    def test_a_list_that_does_not_end_is_no_answer(self):
        self.server.react(ANN, self.asked(), ONE)
        self.server.is_endless = True
        self.assertEqual(self.told(), [])
        self.server.is_endless = False
        self.assertEqual(self.told(), [("chosen", [ONE])])

    def test_a_connection_lost_after_the_look_loses_and_repeats_no_answer(self):
        self.server.react(ANN, self.asked(), ONE)
        self.is_cut = True
        self.assertEqual([self.told(), self.told()], [[("chosen", [ONE])], []])

    def test_an_answer_of_a_look_that_ended_late_is_told_once(self):
        self.server.react(ANN, self.asked(), ONE)
        choice_offer.watch(self.home, self.now)
        self.is_refused = True
        self.assertEqual([self.told(), self.told()], [[("chosen", [ONE])], []])


class FailureTest(ChoiceCase):
    def test_a_long_failure_is_told_once_and_loses_no_answer(self):
        self.server.react(ANN, self.asked(), ONE)
        for name in ("is_refused", "is_down"):
            with self.subTest(name):
                place = self if name == "is_refused" else self.server
                setattr(place, name, True)
                quiet = minute_gate.QUIET
                self.assertEqual([self.watch() for _ in range(5)], [quiet, quiet, UNREADABLE, quiet, quiet])
                setattr(place, name, False)
                self.assertEqual(self.told(), [("chosen", [ONE])] if name == "is_refused" else [])

    def test_the_rest_after_failures_grows_to_a_quarter_of_an_hour(self):
        self.asked()
        self.is_refused = True
        rests = []
        for _ in range(6):
            self.watch()
            with notebook.opened(self.home) as book:
                rests.append(book["retry"] - self.now)
        self.assertEqual(rests, [60, 120, 240, 480, 900, 900])
        self.now += 899
        minute_gate.gate(self.home, ROUTE)
        self.assertEqual(len(self.commands), 6)

    def test_a_good_exit_without_a_look_is_a_failure(self):
        self.asked()
        with patch.object(minute_gate.subprocess, "run") as run:
            run.return_value.returncode = 0
            self.watch()
        with notebook.opened(self.home) as book:
            self.assertEqual(book["failures"], 1)

    def test_a_damaged_book_is_put_aside_and_told_once(self):
        self.asked()
        (self.home / "questions.json").write_text("{", encoding="utf-8")
        self.assertEqual([self.watch(), self.watch()], [{"wakeAgent": True, "incident": "book_damaged"}, minute_gate.QUIET])
        self.assertTrue((self.home / "questions.damaged").exists())


class PrivateTest(ChoiceCase):
    def test_the_environment_gives_the_key_and_the_vault_is_not_asked(self):
        with patch.object(matrix_room.login, "load_store") as store:
            self.assertEqual(choice_offer.check(), {"status": "ready"})
            with patch.dict(choice_offer.os.environ, {matrix_room.KEY_NAME: ""}), self.assertRaises(matrix_room.MatrixError):
                choice_offer.check()
        store.assert_not_called()

    def test_state_and_output_are_private_and_hold_no_key(self):
        self.server.react(ANN, self.asked(), ONE)
        self.now += 1
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(minute_gate.main(ROUTE, self.home), 0)
        path = self.home / "questions.json"
        self.assertEqual((path.stat().st_mode & 0o777, self.home.stat().st_mode & 0o777), (0o600, 0o700))
        self.assertTrue(json.loads(output.getvalue())["wakeAgent"])
        for text in (output.getvalue(), path.read_text(encoding="utf-8"), str(self.commands)):
            self.assertNotIn("invented", text)

    def test_another_account_leaves_nothing_behind(self):
        with patch.object(notebook.os, "geteuid", return_value=-1), self.assertRaises(notebook.Refused):
            choice_offer.show(self.home)
        self.assertFalse(self.home.exists())
