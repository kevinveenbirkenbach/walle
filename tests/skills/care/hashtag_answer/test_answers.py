import json

import explainer
import layout

from ._support import CARD, HOUR, NOW, LedgerCase, question, verdict


def no_hits(text):
    return {1} if "Zebrastein" in text else set()


class ValidatorTest(LedgerCase):
    def test_a_good_answer_passes_also_in_a_fence(self):
        text = json.dumps(verdict(11))
        for answer in (text, f"```json\n{text}\n```"):
            self.assertEqual(len(explainer.checked(answer, no_hits, 11)["cards"]), 11)

    def test_domains_paths_and_long_numbers_are_not_card_text(self):
        for text in ("demo-bank.app", "demo.co.uk", "demo.shop/login", "a/b", "01234567890",
                     "(030) 0000000", "555-010-0000", "1.2 3(4)5-67"):
            with self.subTest(text), self.assertRaises(explainer.Invalid):
                explainer.line("head", text, no_hits)
        self.assertEqual(explainer.line("head", "z.B. Regen", no_hits), "z.B. Regen")

    def test_bad_answers_are_refused(self):
        cards = {
            "link": {"text": "See https://a.test"}, "domain": {"text": "See example.com now"}, "mention": {"text": "Ask @ann"},
            "tag": {"head": "#rain"}, "markup": {"text": "<b>x</b>"}, "phone": {"text": "Call 0301 2345678"},
            "private": {"alt": "The Zebrastein"}, "long": {"text": "word " * 60}, "long word": {"head": "x" * 40},
            "empty": {"alt": " "}, "emoji": {"head": "Rain \U0001f308"}, "number": {"text": 5}, "more": {"extra": "x"},
        }
        answers = {name: json.dumps(verdict(2, cards=[CARD, CARD | change])) for name, change in cards.items()}
        answers |= {
            "too many": json.dumps(verdict(12)), "too few": json.dumps(verdict(1)), "no JSON": "Sure!", "list": "[]", "nothing": "",
            "no field": json.dumps({"allowed": True}), "text for yes": json.dumps(verdict(2, allowed="yes")),
            "language": json.dumps(verdict(2, language="English")), "title": json.dumps(verdict(2, title="x " * 50)),
            "reason": json.dumps({"allowed": False, "reason": "because"}),
            "refusal with text": json.dumps({"allowed": False, "reason": "harm", "text": "x"}),
        }
        for name, answer in answers.items():
            with self.subTest(name), self.assertRaises(explainer.Invalid):
                explainer.checked(answer, no_hits, 11)


class AnswerTest(LedgerCase):
    def test_a_question_becomes_a_gallery_with_cover_and_disclosure(self):
        self.put(question(1))
        self.run_step("watch", NOW)
        entry = self.entry(1)
        self.assertEqual((entry["status"], entry["kind"], len(entry["cards"]), entry["text"]), ("ready", "gallery", 4, ""))
        self.assertIn("AI agent", entry["cards"][0]["alt"])
        self.assertIn("AI agent", (self.home / "drafts" / entry["id"] / "caption.txt").read_text())

    def test_the_model_may_fill_eleven_cards_beside_the_cover(self):
        self.put(question(1))
        self.ask.return_value = json.dumps(verdict(11))
        self.run_step("watch", NOW)
        self.assertEqual((len(self.entry(1)["cards"]), self.ask.call_args.args[2]), (12, 11))

    def test_one_answer_per_hour(self):
        self.put(*map(question, range(3)))
        for minutes in range(0, 60, 10):
            self.run_step("watch", NOW + minutes * 60)
            self.run_step("post", NOW + minutes * 60)
        self.assertEqual(self.ask.call_count, 1)
        self.run_step("watch", NOW + HOUR)
        self.assertEqual(self.ask.call_count, 2)

    def test_a_refusal_uses_the_template(self):
        self.put(question(1))
        self.ask.return_value = json.dumps({"allowed": False, "reason": "harm"})
        self.run_step("watch", NOW)
        entry = self.entry(1)
        self.assertEqual((entry["kind"], entry["reason"], entry["status"], entry["cards"]), ("refusal", "harm", "ready", []))

    def test_private_words_and_empty_questions_never_reach_the_model(self):
        self.put(question(1, text="Where does Zebrastein live?"))
        self.run_step("watch", NOW)
        self.put(question(2, text="?"))
        self.run_step("post", NOW)
        self.run_step("watch", NOW + HOUR)
        self.assertEqual([self.entry(number)["reason"] for number in (1, 2)], ["unclear", "unclear"])
        self.ask.assert_not_called()

    def test_three_bad_answers_end_in_a_refusal(self):
        self.put(question(1))
        self.ask.return_value = "Sure!"
        for turn in range(5):
            self.run_step("watch", NOW + turn * 600)
        self.assertEqual((self.ask.call_count, self.entry(1)["kind"], self.entry(1)["reason"]), (3, "refusal", "failed"))

    def test_a_silent_model_cannot_block_the_queue(self):
        self.put(question(1), question(2))
        self.ask.side_effect = OSError
        lines = [self.run_step("watch", NOW + turn * 600) for turn in range(4)]
        self.assertEqual((list(map(len, lines)), self.entry(1)["tries"], self.entry(1)["status"]), ([1, 0, 0, 0], 3, "ready"))
        self.run_step("post", NOW + HOUR)
        self.run_step("watch", NOW + 2 * HOUR)
        self.assertEqual(self.entry(2)["tries"], 1)


class LayoutTest(LedgerCase):
    look = layout.Look(layout.palette("0"), "Walle, AI agent", lambda text, size: len(text) * size * 0.7)

    def test_the_longest_allowed_texts_fit_and_every_card_says_who_made_it(self):
        head, text = ("abcd " * 10)[:50].strip(), ("abcdefg " * 33)[:260].strip()
        parts = layout.page({"head": head, "text": text}, 2, 12, self.look)
        words = [part for part in parts if isinstance(part, layout.Words)]
        self.assertIn("Walle, AI agent", words[-1].text)
        self.assertLess(max(part.place[1] + part.size for part in words[:-1]), layout.FOOT_TOP - 30)

    def test_a_text_that_does_not_fit_is_refused(self):
        with self.assertRaises(layout.Unfit):
            layout.page({"head": "x" * 60, "text": "y"}, 1, 2, self.look)
