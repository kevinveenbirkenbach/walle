import importlib.util
import json
import sys
import tempfile
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PROGRAM = ROOT / "scripts" / "household" / "wallet"
DOOR = ROOT / "inner" / "skills" / "walle-account-manage" / "walle-wallet-use" / "scripts"
OWNER_KEY = "age1" + "q" * 58
sys.path[:0] = [str(PROGRAM), str(DOOR)]
if importlib.util.find_spec("qrcode") is None:
    sys.modules["qrcode"] = unittest.mock.Mock()


def part(name):
    """Args:
        name: a module of the wallet, such as book or engine.chain.

    Returns:
        The module.
    """
    return importlib.import_module(f"walle_wallet.{name}")


class FakeVault:
    """Args:
        held: what lies in it.
    """

    def __init__(self, **held):
        self.held = held
        self.written = []
        self.ready = False

    def prepare(self):
        self.ready = True

    def read(self, name):
        return self.held.get(name)

    def put(self, name, value):
        self.held[name] = value
        self.written.append(name)

    add = put


class Desk(unittest.TestCase):
    def setUp(self):
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        self.folder = Path(place.name)

    def fields(self, **new):
        """Args:
            new: settings that differ from those of the practice.

        Returns:
            The settings as they stand in the file.
        """
        coin = {"network": "regtest", "server": "server:1:t", "confirmations": 1, "a_day": "1"}
        return {
            "stage": "practice",
            "state": str(self.folder),
            "run": str(self.folder),
            "account": "nobody",
            "owner_key": OWNER_KEY,
            "owners": ["matrix:@owner:example.org"],
            "shared": str(self.folder),
            "tell": ["true"],
            "vault": ["false"],
            "tor": None,
            "vpn_mark": str(self.folder / "mark"),
            "bitcoin": coin,
            "lightning_most": "0.01",
            "handshake": coin,
            **new,
        }

    def settings(self, **new):
        path = self.folder / "settings.json"
        path.write_text(json.dumps(self.fields(**new)), encoding="utf-8")
        return part("settings").load(path)
