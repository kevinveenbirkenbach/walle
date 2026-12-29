import unittest

from tests.skills.wallet._wallet import Desk, part

money, networks, problem = part("money"), part("networks"), part("problem")
WORLD = "q" * 39


class Money(unittest.TestCase):
    def test_amounts_become_whole_numbers_and_come_back(self):
        for coin, text, whole in (("bitcoin", "0.0015", 150000), ("handshake", "2.5", 2500000), ("lightning", "21", 2100000000)):
            with self.subTest(text=text):
                self.assertEqual(whole, money.smallest(coin, text))
                self.assertEqual(text, money.plain(coin, whole))

    def test_what_is_no_amount_is_refused(self):
        wrong = ("0", "-1", "1e3", "1,5", "", "!", "0.000000001", " 1", "١", "0.0000001")
        for text in wrong:
            with self.subTest(text=text), self.assertRaises(problem.Refused):
                money.smallest("handshake", text)


class Networks(unittest.TestCase):
    addresses = {
        ("bitcoin", "mainnet"): f"bc1q{WORLD}",
        ("bitcoin", "signet"): f"tb1q{WORLD}",
        ("bitcoin", "regtest"): f"bcrt1q{WORLD}",
        ("handshake", "main"): f"hs1q{WORLD}",
        ("handshake", "testnet"): f"ts1q{WORLD}",
        ("handshake", "regtest"): f"rs1q{WORLD}",
    }

    def test_an_address_is_good_for_its_own_network_only(self):
        for own in networks.NETWORKS:
            for place, address in self.addresses.items():
                with self.subTest(own=own.title, address=place):
                    if place == (own.coin, own.name):
                        networks.check_address(own, address)
                    else:
                        with self.assertRaises(problem.WrongAddress):
                            networks.check_address(own, address)

    def test_an_invoice_is_good_for_its_own_network_only(self):
        ends = "1" + "q" * 120
        for own in networks.NETWORKS[:3]:
            for start in ("lnbc", "lntbs", "lnbcrt", "lntb"):
                with self.subTest(own=own.title, start=start):
                    if start == own.invoice:
                        networks.check_invoice(own, f"{start}2500u{ends}")
                        networks.check_invoice(own, f"{start}{ends}")
                    else:
                        with self.assertRaises(problem.WrongAddress):
                            networks.check_invoice(own, f"{start}2500u{ends}")

    def test_no_network_of_the_other_stage_is_taken(self):
        for coin, name, stage in (("bitcoin", "mainnet", "practice"), ("handshake", "regtest", "real"), ("bitcoin", "main", "real")):
            with self.subTest(name=name), self.assertRaises(problem.Refused):
                networks.network(coin, name, stage)


class Settings(Desk):
    def test_a_missing_or_an_unknown_field_is_refused(self):
        for change in ({"more": 1}, {"stage": "later"}, {"bitcoin": {"network": "regtest"}}):
            with self.subTest(change=change), self.assertRaises(problem.Refused):
                self.settings(**change)
        self.assertEqual("regtest", self.settings().coins["bitcoin"].network.name)


if __name__ == "__main__":
    unittest.main()
