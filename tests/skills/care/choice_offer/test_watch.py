import json
from unittest.mock import patch

import choice_offer
import matrix_room

from ._support import ANN, BOB, ME, NOW, ONE, TWO, WORDS, ChoiceCase


class VoteTest(ChoiceCase):
    def test_own_emojis_and_those_of_others_never_wake(self):
        question = self.asked()
        self.server.react(BOB, question, ONE)
        self.assertEqual([self.watch(), self.watch()], [choice_offer.QUIET] * 2)

    def test_an_answer_wakes_once(self):
        question = self.asked()
        self.server.react(ANN, question, "2\u20e3")
        report = self.watch()
        self.assertEqual((report["answers"][0]["emojis"], report["answers"][0]["lines"]), ([TWO], [f"{TWO} Black"]))
        self.assertEqual(self.watch(), choice_offer.QUIET)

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
    def test_without_a_question_nothing_is_read(self):
        with patch.object(matrix_room, "key_from") as key:
            self.assertEqual(self.watch(), choice_offer.QUIET)
        key.assert_not_called()
        self.assertEqual(self.server.reads, [])

    def test_a_closed_question_is_not_followed(self):
        question = self.asked()
        name = choice_offer.show(self.home)["questions"][0]["id"]
        choice_offer.close(self.home, name)
        self.server.react(ANN, question, ONE)
        self.assertEqual(self.told(), [])

    def test_an_old_question_ends(self):
        self.asked()
        later = NOW + 8 * choice_offer.DAY
        self.assertEqual(choice_offer.watch(self.home, later)["answers"][0]["status"], "expired")
        self.assertEqual(choice_offer.watch(self.home, later), choice_offer.QUIET)

    def test_a_list_that_does_not_end_is_no_answer(self):
        self.server.react(ANN, self.asked(), ONE)
        self.server.is_endless = True
        self.assertEqual(self.told(), [])
        self.server.is_endless = False
        self.assertEqual(self.told(), [("chosen", [ONE])])

    def test_a_server_that_is_down_is_told_once_and_loses_no_answer(self):
        self.server.react(ANN, self.asked(), ONE)
        self.server.is_down = True
        self.assertEqual([self.told() for _ in range(9)], [[]] * 9)
        with self.assertRaises(SystemExit):
            self.watch()
        self.assertEqual(self.told(), [])
        self.server.is_down = False
        self.assertEqual(self.told(), [("chosen", [ONE])])

    def test_the_vault_gives_the_key_when_the_timetable_took_it_away(self):
        with patch.object(matrix_room.login, "load_store") as store, patch.object(matrix_room.login, "VaultAccess") as access:
            access.return_value.token.return_value = "stored"
            self.assertEqual(matrix_room.key_from({}), "stored")
            store.side_effect = OSError
            with self.assertRaises(matrix_room.MatrixError):
                matrix_room.key_from({})

    def test_the_check_does_not_trust_the_key_of_the_environment(self):
        with patch.object(matrix_room.login, "load_store"), patch.object(matrix_room.login, "VaultAccess") as access:
            access.return_value.token.side_effect = ["stored", None]
            self.assertEqual(choice_offer.check(), {"status": "ready"})
            with self.assertRaises(matrix_room.MatrixError):
                choice_offer.check()

    def test_the_book_is_private_and_holds_no_key(self):
        self.asked()
        path = self.home / "questions.json"
        self.assertEqual((path.stat().st_mode & 0o777, self.home.stat().st_mode & 0o777), (0o600, 0o700))
        record = next(iter(json.loads(path.read_text(encoding="utf-8"))["questions"].values()))
        self.assertNotIn("invented", list(map(str, record.values())))
