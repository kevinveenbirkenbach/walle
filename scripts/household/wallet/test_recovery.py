import secrets
import unittest
from importlib.util import find_spec
from io import BytesIO

from pykeepass import PyKeePass, create_database
from pyrage import DecryptError, decrypt, x25519


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(find_spec("scripts.household.wallet.practice"), "missing practice wallet")
        from . import practice

        self.wallet = practice
        self.password = secrets.token_urlsafe(32)
        self.owner = x25519.Identity.generate()
        self.buffer = BytesIO()
        create_database(self.buffer, password=self.password)

    def test_round_trip(self):
        blob = self.buffer.getvalue()
        prefixes = {"HNS": "ts1q", "BTC": "tb1q", "ETH": "0x", "SOL": "", "ADA": "addr_test1", "XMR": "",
                    "DOGE": "", "LTC": "tltc1", "BCH": "bchtest:", "BNB": "0x", "POL": "0x", "TRX": "T", "XRP": "r"}
        for ticker, prefix in prefixes.items():
            blob, sealed, address = self.wallet.provision(blob, self.password, ticker, self.owner.to_public())
            self.assertTrue(address.startswith(prefix) and len(address) > 30)
            backup = decrypt(sealed, [self.owner])
            self.assertTrue(self.wallet.recover(backup, ticker) == address)
            self.assertFalse(backup in blob)
            with self.assertRaises(RuntimeError):
                self.wallet.provision(blob, self.password, ticker, self.owner.to_public())
        self.assertEqual(len(PyKeePass(BytesIO(blob), password=self.password).entries), len(prefixes))

    def test_token_identity_requires_chain_and_contract(self):
        _, sealed, address = self.wallet.provision(self.buffer.getvalue(), self.password, "ETH", self.owner.to_public())
        backup = decrypt(sealed, [self.owner])
        for ticker, contract in (("USDC", "0x1c7D4B196Cb0C7B01d743Fbc6116a902379C7238"),
                                 ("EURC", "0x08210F9170F89Ab7658F0B5E3fF39b0E03C594D4")):
            self.assertTrue(self.wallet.token_recipient(backup, ticker, 11155111, contract) == address)
            for network, supplied in ((1, contract), (11155111, "0x" + "0" * 40)):
                with self.assertRaises(ValueError):
                    self.wallet.token_recipient(backup, ticker, network, supplied)

    def test_wrong_recipient_and_network(self):
        _, sealed, _ = self.wallet.provision(self.buffer.getvalue(), self.password, "HNS", self.owner.to_public())
        with self.assertRaises(DecryptError):
            decrypt(sealed, [x25519.Identity.generate()])
        with self.assertRaises(ValueError):
            self.wallet.recover(decrypt(sealed, [self.owner]), "BTC")
        for unsupported in ("BTC-mainnet", "HNS-mainnet", "USDT", "Lightning"):
            with self.assertRaises(ValueError):
                self.wallet.provision(self.buffer.getvalue(), self.password, unsupported, self.owner.to_public())
