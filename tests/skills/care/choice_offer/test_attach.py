import ballot
import choice_offer
import matrix_room

from ._support import ANN, BOB, BODY, ME, ONE, ROOM, TWO, WORDS, ChoiceCase


class AttachTest(ChoiceCase):
    def test_every_offered_emoji_stands_on_the_question_in_order(self):
        question = self.server.ask(BODY)
        self.assertEqual(self.offer(question)["emojis"], [ONE, TWO, WORDS])
        self.assertEqual(self.server.emojis_of(ME), [ONE, TWO, WORDS])

    def test_a_second_run_adds_nothing(self):
        question = self.asked()
        self.offer(question)
        self.assertEqual(self.server.emojis_of(ME), [ONE, TWO, WORDS])
        self.assertEqual(len(choice_offer.show(self.home)["questions"]), 1)

    def test_a_cut_off_run_adds_only_what_is_missing(self):
        question = self.server.ask(BODY)
        self.server.react(ME, question, "1\u20e3")
        self.server.react(ANN, question, TWO)
        self.offer(question)
        self.assertEqual([relation["key"] for relation in self.server.writes.values()], [TWO, WORDS])

    def test_the_same_emoji_has_the_same_transaction(self):
        question = self.server.ask(BODY)
        client = matrix_room.Client("https://matrix.example.org", "invented")
        for _ in range(2):
            client.react(ROOM, question, ONE)
        self.assertEqual((len(self.server.writes), self.server.emojis_of(ME)), (1, [ONE]))

    def test_a_lost_emoji_is_an_error_and_nothing_is_followed(self):
        self.server.is_deaf = True
        with self.assertRaises(matrix_room.MatrixError):
            self.offer(self.server.ask(BODY))
        self.assertEqual(choice_offer.show(self.home)["questions"], [])

    def test_a_busy_server_gets_a_pause(self):
        self.server.busy = 2
        self.asked()
        self.assertEqual((self.pause.call_count, self.server.emojis_of(ME)), (2, [ONE, TWO, WORDS]))

    def test_only_an_own_unedited_question_gets_emojis(self):
        edited, removed = self.server.ask(BODY), self.server.ask(BODY)
        change = self.server.edit(ME, edited)
        self.server.redact(removed)
        foreign = self.server.add(ANN, "m.room.message", {"body": BODY})
        secret = self.server.add(ME, "m.room.encrypted", {"ciphertext": "x"})
        for question in (edited, change, removed, foreign, secret):
            with self.subTest(question), self.assertRaises(ballot.Unfit):
                self.offer(question)
        self.assertEqual(self.server.writes, {})

    def test_the_respondent_is_somebody_else_in_the_room(self):
        question = self.server.ask(BODY)
        for person in (ME, "@stranger:example.org"):
            with self.subTest(person), self.assertRaises(ballot.Unfit):
                choice_offer.attach(self.home, ROOM, question, person)
        self.offer(question)
        with self.assertRaises(ballot.Unfit):
            choice_offer.attach(self.home, ROOM, question, BOB)


class OffersTest(ChoiceCase):
    def test_list_signs_and_bold_letters_do_not_matter(self):
        body = f"Tea?\n- **1\u20e3 Mint**\n* {TWO} Black\n{WORDS} Own words"
        self.assertEqual(list(ballot.offers(body)), [ONE, TWO, WORDS])

    def test_other_texts_are_no_choice(self):
        bodies = (
            "Tea?", f"{ONE} Mint\n{WORDS} Own", f"{ONE} Mint\n{TWO} Black", f"{TWO} Black\n{ONE} Mint\n{WORDS} Own",
            f"{ONE} Mint\n{ONE} Black\n{WORDS} Own", f"{ONE} Mint {TWO} Black\n{WORDS} Own",
        )
        for body in bodies:
            with self.subTest(body), self.assertRaises(ballot.Unfit):
                ballot.offers(body)
