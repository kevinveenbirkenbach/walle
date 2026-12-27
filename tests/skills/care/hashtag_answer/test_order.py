import json

import ledger as ledgers
import turns

from ._support import HOUR, LIMITS, NOW, LedgerCase, question


class OrderTest(LedgerCase):
    def order(self, *entries):
        self.put(*entries)
        with ledgers.opened(self.home) as book:
            return [int(entry["id"], 16) for entry in turns.ordered(book, LIMITS, NOW)]

    def test_up_to_six_the_oldest_is_first(self):
        found = self.order(*(question(number, asked=NOW - number * HOUR, text="x" * 100 * number) for number in range(1, 7)))
        self.assertEqual(found, [6, 5, 4, 3, 2, 1])

    def test_above_six_urgent_then_new_people_then_short_ones(self):
        found = self.order(
            question(1, asked=NOW - 5 * HOUR, author="ann@a.test"), question(2, asked=NOW - 4 * HOUR, author="ann@a.test"),
            question(3, asked=NOW - 3 * HOUR, text="x" * 161), question(4, asked=NOW - 2 * HOUR), question(5, asked=NOW - HOUR),
            question(6), question(7, asked=NOW - 19 * HOUR), question(8, asked=NOW - 18 * HOUR, text="x" * 500),
        )
        self.assertEqual(found, [7, 8, 1, 4, 5, 6, 3, 2])

    def test_somebody_who_got_an_answer_today_lets_others_go_first(self):
        answered = question(20, author="ann@a.test", status="done", kind="gallery", answered=NOW - 2 * HOUR)
        found = self.order(answered, question(1, asked=NOW - HOUR, author="ann@a.test"), *map(question, range(2, 8)))
        self.assertEqual(found, [2, 3, 4, 5, 6, 7, 1])

    def test_nobody_is_passed_over_without_a_word(self):
        self.put(*(question(number, text="x" * (number * 20 + 10)) for number in range(30)))
        with ledgers.opened(self.home) as book:
            for hour in range(25):
                turns.expire(book, LIMITS, NOW + hour * HOUR)
                for entry in turns.ordered(book, LIMITS, NOW + hour * HOUR)[:1]:
                    entry["status"] = "done"
            self.assertEqual((len(book.entries("done")), len(book.entries("ready")), len(book.entries("waiting"))), (24, 6, 0))
            self.assertEqual({entry["kind"] for entry in book.entries("ready")}, {"apology"})


class EndTest(LedgerCase):
    def test_after_24_hours_one_apology_and_no_model(self):
        self.put(question(1, asked=NOW - 24 * HOUR), question(2, asked=NOW - 24 * HOUR + 1))
        self.ask.side_effect = OSError
        self.run_step("watch", NOW)
        self.assertEqual([self.entry(number)["kind"] for number in (1, 2)], ["apology", ""])
        self.assertEqual(self.entry(1)["text"], "")
        self.assertEqual(self.ask.call_count, 1)
        self.run_step("post", NOW)
        self.run_step("post", NOW)
        self.assertEqual((self.entry(1)["status"], self.state()["days"]["2026-12-27"]["expired"]), ("shown", 1))

    def test_a_flood_gets_ten_apologies_and_a_person_one(self):
        old = NOW - 25 * HOUR
        self.put(question(1, asked=old - 1, author="ann@a.test"), question(2, asked=old, author="ann@a.test"),
                 *(question(number, asked=old) for number in range(3, 23)))
        self.run_step("watch", NOW)
        entries = self.state()["items"].values()
        ready = [entry["author"] for entry in entries if entry["status"] == "ready"]
        self.assertEqual((len(ready), ready.count("ann@a.test")), (10, 1))
        self.assertEqual(self.state()["days"]["2026-12-27"]["dropped"], 12)
        self.ask.assert_not_called()

    def test_an_answer_that_waited_too_long_becomes_an_apology(self):
        self.put(question(1, asked=NOW - 25 * HOUR, status="ready", kind="gallery"))
        self.run_step("post", NOW)
        self.assertEqual((self.entry(1)["kind"], self.entry(1)["status"]), ("apology", "shown"))


class DoorTest(LedgerCase):
    def test_two_per_person_and_a_full_queue(self):
        with ledgers.opened(self.home) as book:
            mine = [turns.take_in(book, question(number, author="ann@a.test"), LIMITS, NOW) for number in range(3)]
            others = [turns.take_in(book, question(number, author=f"p@{number}.test"), LIMITS, NOW) for number in range(3, 63)]
            self.assertEqual((mine, others.count(True)), ([True, True, False], 58))
            self.assertEqual(book.today(NOW)["dropped"], 3)

            self.assertEqual(len(book.lines), 1)

    def test_one_server_cannot_fill_the_queue(self):
        with ledgers.opened(self.home) as book:
            accepted = [turns.take_in(book, question(i), LIMITS, NOW) for i in range(8)]
            self.assertEqual(accepted.count(True), 6)
            self.assertTrue(turns.take_in(book, question(9, author="p@b.test"), LIMITS, NOW))

    def test_a_second_run_at_the_same_time_stays_out(self):
        with ledgers.opened(self.home), self.assertRaises(ledgers.Busy), ledgers.opened(self.home):
            pass

    def test_a_broken_write_leaves_the_old_state(self):
        self.put(question(1))
        with ledgers.opened(self.home) as book:
            book.state["items"]["bad"] = object()
            with self.assertRaises(TypeError):
                book.save()
        self.assertEqual(list(json.loads((self.home / "state.json").read_text())["items"]), [f"{1:012x}"])
