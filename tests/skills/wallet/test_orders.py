import contextlib
import json
import os
import signal
import time
import unittest.mock
from types import SimpleNamespace

from tests.skills.wallet._wallet import Desk, FakeVault, part

top = part("__main__")
book, commands, pay = part("talk.book"), part("commands"), part("talk.pay")
keys, networks, problem, purse = part("safe.keys"), part("networks"), part("problem"), part("purse")
HOUR = 3600
FIRST, OTHER = "first address", "other address"


class FakeWallet:
    """Args:
        sent: the marks of the payments that are in the network.
    """

    def __init__(self, sent):
        self.sent = sent
        self.breaks = False
        self.refuses = False
        self.signs = False

    def find_sent(self, _payment, known):
        return [mark for mark in self.sent if mark not in known]

    def send(self, _payment, keep):
        if self.signs:
            keep("signed")
        if self.refuses:
            raise problem.Refused("no")
        self.sent.append(f"mark {len(self.sent)}")
        if self.breaks:
            raise problem.Unsure("nobody knows")
        return self.sent[-1]

    def fee_paid(self, payment, _mark):
        return payment.fee


class Payments(Desk):
    def setUp(self):
        super().setUp()
        self.wallet = FakeWallet([])
        coin = self.fields()["bitcoin"] | {"a_day": "0.00001200"}
        wallets = SimpleNamespace(settings=self.settings(bitcoin=coin), online=lambda _coin: contextlib.nullcontext(self.wallet))
        self.book = book.Book(self.folder / "book.json")
        self.payments = pay.Payments(wallets, self.book, unittest.mock.Mock(), unittest.mock.Mock())

    def prepared(self, age):
        """Args:
            age: how many seconds ago it got its number.

        Returns:
            The number of a payment.
        """
        known = dict(coin="bitcoin", address="a", amount=500, purpose="p", fee=1, asked_by="walle", begun=None, signed=None, mark=None)
        return self.book.add(book.Payment(number=0, made=time.time() - age, paid=None, **known)).number

    def test_an_old_number_pays_nothing_unless_it_was_paid_already(self):
        number = self.prepared(HOUR + 60)
        with self.assertRaises(problem.Refused):
            self.payments.send(number)
        self.assertEqual([], self.wallet.sent)
        self.wallet.sent.append("found in the network")
        self.payments.send(number)
        self.assertEqual("found in the network", self.book.find(number).mark)

    def test_a_payment_that_nobody_is_sure_of_comes_before_another_one_like_it(self):
        first, second = self.prepared(60), self.prepared(0)
        self.wallet.breaks = True
        with self.assertRaises(problem.Unsure):
            self.payments.send(first)
        self.wallet.breaks = False
        for step in (lambda: self.payments.send(second), lambda: self.payments.prepare(self.book.find(second), True)):
            with self.assertRaises(problem.Refused) as refused:
                step()
            self.assertIn(str(first), str(refused.exception))
        self.payments.send(first)
        self.payments.send(second)
        self.assertEqual(["mark 0", "mark 1"], self.wallet.sent)

    def test_an_unsure_payment_goes_on_after_an_hour(self):
        number = self.prepared(HOUR + 60)
        self.book.change(number, begun=time.time() - HOUR)
        self.payments.send(number)
        self.assertEqual(["mark 0"], self.wallet.sent)

    def test_an_unsure_payment_of_yesterday_needs_room_again(self):
        number, other = self.prepared(0), self.prepared(0)
        yesterday = time.time() - pay.A_DAY - 60
        self.book.change(number, begun=yesterday)
        self.book.change(other, begun=time.time(), paid=time.time(), amount=900)
        with self.assertRaisesRegex(problem.Refused, "WALLET_BITCOIN_A_DAY"):
            self.payments.send(number)
        self.assertEqual([], self.wallet.sent)
        self.assertIsNotNone(self.book.find(number).begun)
        self.book.change(other, begun=yesterday)
        self.payments.send(number)
        self.assertEqual(["mark 0"], self.wallet.sent)

    def test_no_more_than_the_daily_limit_leaves_in_a_day(self):
        first, second, third = (self.prepared(0) for _ in range(3))
        self.payments.send(first)
        self.payments.send(second)
        with self.assertRaisesRegex(problem.Refused, "WALLET_BITCOIN_A_DAY"):
            self.payments.send(third)
        self.assertEqual(2, len(self.wallet.sent))
        self.book.change(first, begun=time.time() - pay.A_DAY - 60)
        self.payments.send(third)
        self.assertEqual(3, len(self.wallet.sent))

    def test_lightning_and_bitcoin_share_one_daily_limit(self):
        first, second, third = (self.prepared(0) for _ in range(3))
        for number in (first, second):
            self.book.change(number, coin="lightning")
            self.payments.send(number)
        with self.assertRaises(problem.Refused):
            self.payments.send(third)

    def test_an_unsure_payment_goes_on_although_the_limit_is_reached(self):
        number = self.prepared(0)
        self.wallet.breaks = True
        with self.assertRaises(problem.Unsure):
            self.payments.send(number)
        self.book.change(self.prepared(0), begun=time.time(), paid=time.time(), amount=900)
        self.payments.send(number)
        self.assertEqual("mark 0", self.book.find(number).mark)

    def test_only_a_refused_payment_that_was_not_signed_counts_as_not_begun(self):
        self.wallet.refuses = True
        for signs in (False, True):
            self.wallet.signs = signs
            number = self.prepared(0)
            with self.subTest(signs=signs), self.assertRaises(problem.Refused):
                self.payments.send(number)
            self.assertEqual(signs, self.book.find(number).begun is not None)


class Run(Desk):
    def run_with(self, vaults, *wish, **new):
        """Args:
            vaults: the vault of each stage.
            wish: the command line behind walle-wallet.
            new: settings that differ from those of the practice.

        Returns:
            The exit status, and what the engines were asked to do.
        """
        engine = unittest.mock.Mock(coin="bitcoin")
        fakes = {"Vault": lambda _command, stage: vaults[stage]}
        with (
            unittest.mock.patch.multiple(purse, **fakes, ENGINES={"bitcoin": lambda _settings: engine}),
            unittest.mock.patch.multiple(commands, **fakes),
            contextlib.redirect_stdout(None),
        ):
            return top.run(self.settings(**new), top.parser().parse_args(wish)), engine

    def test_no_way_out_counts_when_walle_looks_into_his_wallet(self):
        settings = self.settings()
        record = keys.Record("bitcoin", "regtest", "words", "lock", "door", FIRST)
        answer = {"day": "today", "of": [settings.owner_key, FIRST]}
        vault = FakeVault(**{"bitcoin-words": json.dumps(vars(record)), "bitcoin-opened": json.dumps(answer)})
        pages = book.Book(self.folder / "book.json")
        pages.begin("bitcoin")
        pages.save()
        status, engine = self.run_with({"practice": vault}, "look")
        self.assertEqual(1, status)
        engine.online.assert_not_called()
        self.assertEqual({"bitcoin": ["no way out"]}, json.loads(vault.held["steps"])["done"])

    def test_no_real_words_before_the_practice_is_complete(self):
        coin = {"network": "mainnet", "server": None, "confirmations": 3, "a_day": "1"}
        real = {"stage": "real", "bitcoin": coin, "handshake": coin | {"network": "main"}}
        vaults = {"practice": FakeVault(), "real": FakeVault()}
        status, engine = self.run_with(vaults, "open", "bitcoin", **real)
        self.assertEqual(1, status)
        engine.invent.assert_not_called()
        self.assertEqual({}, vaults["real"].held)


    def test_real_money_never_goes_back_to_play_money(self):
        vaults = {"practice": FakeVault(), "real": FakeVault(**{"handshake-words": "{}", "bitcoin-words": "{}"})}
        status, engine = self.run_with(vaults, "open", "bitcoin")
        self.assertEqual(1, status)
        engine.invent.assert_not_called()
        self.assertEqual({}, vaults["practice"].held)

    def test_a_stopped_command_cleans_up_and_a_second_signal_does_not_disturb_it(self):
        for each in top.LEAVE:
            self.addCleanup(signal.signal, each, signal.getsignal(each))
            signal.signal(each, signal.SIG_DFL)
        top.end_in_order()
        cleaned = []
        with self.assertRaises(SystemExit):
            try:
                os.kill(os.getpid(), signal.SIGTERM)
                time.sleep(5)
            finally:
                os.kill(os.getpid(), signal.SIGINT)
                cleaned.append(True)
        self.assertEqual([True], cleaned)


class Copies(Desk):
    def keys(self, vault):
        engine = unittest.mock.Mock(coin="bitcoin")
        engine.invent.return_value = ("new words", OTHER)
        return keys.Keys(self.settings(), vault, engine)

    def test_words_that_got_lost_are_not_replaced(self):
        vault = FakeVault(**{"bitcoin-opened": "{}"})
        with self.assertRaises(problem.Refused):
            self.keys(vault).make()
        self.assertNotIn("bitcoin-words", vault.held)

    def test_the_secret_part_of_a_key_is_named_as_what_it_is(self):
        with self.assertRaisesRegex(problem.Refused, "Throw this key away"):
            part("settings").need_owner_key("AGE-SECRET-KEY-1QQQ")

    def test_the_answer_of_the_owner_counts_for_one_key_and_one_wallet(self):
        settings = self.settings()
        record = keys.Record("bitcoin", "regtest", "words", "lock", "door", FIRST)
        for of, good in (
            ([settings.owner_key, FIRST], True),
            ([settings.owner_key, OTHER], False),
            (["age1other", FIRST], False),
        ):
            vault = FakeVault(**{"bitcoin-opened": json.dumps({"day": "today", "of": of})})
            with self.subTest(of=of):
                self.assertEqual(good, self.keys(vault).is_opened(record))


if __name__ == "__main__":
    unittest.main()
