import json
import time
import unittest.mock

from tests.skills.wallet._wallet import Desk, FakeVault, part

book, chain, handshake, problem = part("talk.book"), part("engine.chain"), part("engine.handshake"), part("problem")
report, steps, turn = part("talk.report"), part("talk.steps"), part("safe.turn")
DAY = 86400


def payment(**new):
    known = dict(coin="bitcoin", address="a", amount=5, purpose="p", fee=1, asked_by="walle", made=time.time())
    return book.Payment(**{"number": 0, "begun": None, "signed": None, "mark": None, "paid": None, **known, **new})


class Book(Desk):
    def book(self):
        return book.Book(self.folder / "book.json")

    def test_a_number_is_written_down_before_anybody_hears_it(self):
        kept = self.book().add(payment())
        self.assertEqual(kept, self.book().find(kept.number))
        with self.assertRaises(problem.Refused):
            self.book().find(kept.number + 1)

    def test_a_twin_is_the_same_payment_out_of_the_last_hour(self):
        first = self.book().add(payment())
        self.assertEqual(first, self.book().twin(payment()))
        self.assertEqual(first, self.book().twin(payment(purpose="q")))
        for other in ({"coin": "handshake"}, {"address": "b"}, {"amount": 6}):
            with self.subTest(other=other):
                self.assertIsNone(self.book().twin(payment(**other)))
        with unittest.mock.patch.object(book.time, "time", return_value=time.time() + book.SAME_WITHIN):
            self.assertIsNone(self.book().twin(payment()))

    def test_the_hour_of_a_twin_begins_again_when_it_is_paid(self):
        first = self.book().add(payment(made=time.time() - book.SAME_WITHIN - 60))
        self.assertIsNone(self.book().twin(payment()))
        self.book().change(first.number, paid=time.time(), mark="m")
        self.assertEqual(first.number, self.book().twin(payment()).number)

    def test_a_damaged_book_stops_everything(self):
        (self.folder / "book.json").write_text("{", encoding="utf-8")
        with self.assertRaises(problem.Refused):
            self.book()

    def test_the_page_holds_everything_and_no_address(self):
        pages = self.book()
        kept = pages.add(payment(address="secret-place", purpose="<b>glue</b>"))
        pages.change(kept.number, paid=time.time(), mark="m")
        pages.begin("handshake")
        pages.note_gift("handshake", "x", 2500000)
        page = report.Report(self.settings(), pages).write_page().read_text(encoding="utf-8")
        for text in ("&lt;b&gt;glue", "2.5 HNS", "play money"):
            self.assertIn(text, page)
        self.assertNotIn("secret-place", page)


class Addresses(unittest.TestCase):
    def test_no_address_lies_further_out_than_a_new_wallet_looks(self):
        free = [f"a{number}" for number in range(20)]
        electrum = unittest.mock.Mock()
        electrum.on.return_value = free
        wallet = chain.Bitcoin(electrum, unittest.mock.Mock(first=free[0]))
        shown = self.shown_after(45, wallet, [])
        self.assertEqual(free[8:] + free[1:8], shown)

    @staticmethod
    def shown_after(rounds, wallet, shown):
        """Args:
            rounds: how often somebody asks for an address.
            wallet: the open wallet.
            shown: the addresses somebody got already.

        Returns:
            The addresses somebody got afterwards, the oldest first.
        """
        for _ in range(rounds):
            address = wallet.new_address(shown)
            shown = [each for each in shown if each != address] + [address]
        return shown

    def test_handshake_shows_no_more_than_twenty_that_nobody_paid_to(self):
        made, paid = [], []

        def hsd(verb, _path, **_body):
            if verb == "GET":
                return [{"hash": each, "outputs": [{"address": each, "path": "own"}]} for each in paid]
            made.append(f"h{len(made)}")
            return {"address": made[-1]}

        wallet = handshake.Handshake(unittest.mock.Mock(wallet=hsd), unittest.mock.Mock(), "walle")
        shown = self.shown_after(45, wallet, [])
        self.assertEqual(20, len(made))
        self.assertEqual(made[5:] + made[:5], shown)
        paid.append(made[7])
        self.shown_after(3, wallet, shown)
        self.assertEqual(21, len(made))


class Steps(Desk):
    def steps(self, vault):
        return steps.Steps(self.settings(), vault)

    def complete(self, vault):
        """Args:
            vault: gets each step of the practice.
        """
        for coin, needed in steps.NEEDED.items():
            for step in needed:
                self.steps(vault).note(coin, step)
        self.steps(vault).keep()

    def test_real_money_waits_for_two_weeks_and_for_each_step(self):
        vault = FakeVault()
        self.assertIn("make wallet-test", steps.missing(vault, time.time())[0])
        self.complete(vault)
        self.assertIn("14 days", steps.missing(vault, time.time())[0])
        later = time.time() + 14 * DAY + 60
        self.assertEqual([], steps.missing(vault, later))
        kept = json.loads(vault.held["steps"])
        for coin, needed in steps.NEEDED.items():
            for step in needed:
                done = {**kept["done"], coin: [each for each in needed if each != step]}
                vault.held["steps"] = json.dumps({**kept, "done": done})
                with self.subTest(coin=coin, step=step):
                    self.assertEqual([f"{coin}: '{step}' has not worked yet."], steps.missing(vault, later))
        with self.assertRaises(problem.Refused):
            steps.need_practice(vault)

    def test_a_lost_box_keeps_the_steps(self):
        vault = FakeVault()
        self.steps(vault).note("bitcoin", "pay")
        self.steps(vault).keep()
        (self.folder / "steps.json").unlink()
        self.steps(vault).note("bitcoin", "receive")
        self.steps(vault).keep()
        self.assertEqual(["pay", "receive"], json.loads(vault.held["steps"])["done"]["bitcoin"])

    def test_the_vault_is_asked_only_when_there_is_something_new(self):
        vault = FakeVault()
        for _ in range(3):
            self.steps(vault).note("bitcoin", "pay")
            self.steps(vault).keep()
        self.assertEqual(["steps"], vault.written)


class Turn(Desk):
    def turn(self, vault):
        return turn.Turn(vault, self.folder / "turn.json")

    def test_only_the_end_of_the_last_run_counts_as_fresh(self):
        vault = FakeVault()
        self.turn(vault).begin_use()
        with self.turn(vault).counted(self.turn(vault).number(), lambda: True):
            old = (self.folder / "turn.json").read_text(encoding="utf-8")
            self.assertFalse(self.turn(vault).is_fresh(1))
        self.assertTrue(self.turn(vault).is_fresh(self.turn(vault).number()))
        (self.folder / "turn.json").write_text(old, encoding="utf-8")
        self.assertFalse(self.turn(vault).is_fresh(self.turn(vault).number()))
        (self.folder / "turn.json").unlink()
        self.assertFalse(self.turn(vault).is_fresh(self.turn(vault).number()))

    def test_the_vault_counts_before_the_wallet_program_starts(self):
        vault = FakeVault(**{turn.COUNTER: "4"})
        with self.turn(vault).counted(4, lambda: True):
            self.assertEqual("5", vault.held[turn.COUNTER])
        with self.turn(FakeVault()).counted(None, lambda: True):
            pass


if __name__ == "__main__":
    unittest.main()
