import json
import unittest.mock
from contextlib import contextmanager
from types import SimpleNamespace

from tests.skills.wallet._wallet import Desk, FakeVault, part

channels, lightning, problem = part("safe.channels"), part("engine.lightning"), part("problem")
POINT, OTHER = "aaaaaaaa:0", "bbbbbbbb:1"


class FakeLightning:
    """Args:
        live: state of each channel by its name.
        lost: the same for channels of which only the backup is left.
        log: gets what was done.
    """

    def __init__(self, live, lost, log):
        self.live, self.lost, self.log = live, lost, log
        self.answers = True
        self.spent, self.settled = set(), set()

    def channels(self):
        return [{"channel_point": point, "capacity": 600000} for point, state in self.live.items() if state != "REDEEMED"]

    def states(self):
        return self.live, self.lost

    def backup(self, point):
        return f"backup of {point}"

    def put_back(self, backup):
        self.log.append(("put back", backup))

    def is_spent(self, point):
        return point in self.spent

    def is_settled(self, point):
        return point in self.settled

    def ask_to_close(self, point):
        self.log.append(("ask", point))
        return self.answers

    def knows(self, _node):
        return POINT in self.live

    def opening_fee(self, _amount):
        return 1

    def open(self, _node, _amount):
        self.log.append(("open", POINT))
        self.live[POINT] = "OPENING"
        return POINT


class FakeEngine:
    """Args:
        lightning: what the open wallet gives.
        old: the backups in the old wallet file.
    """

    def __init__(self, lightning, old):
        self.lightning, self.old = lightning, old
        self.ended_well = True

    def take_backups(self, _record):
        self.lightning.log.append(("take backups", None))
        return self.old

    def forget(self):
        self.lightning.log.append(("forget", None))

    @contextmanager
    def online(self, _record, _way):
        self.lightning.log.append(("online", None))
        yield SimpleNamespace(), self.lightning


class Node(unittest.TestCase):
    def test_the_same_node_in_capital_letters_is_the_same_node(self):
        rows = [{"state": "OPEN", "remote_pubkey": "02ab"}]
        found = lightning.Lightning(SimpleNamespace(on=lambda _command: rows), SimpleNamespace(lock="lock"))
        self.assertTrue(found.knows("02AB@host:9735"))
        self.assertFalse(found.knows("02AC@host:9735"))


class Channels(Desk):
    def setUp(self):
        super().setUp()
        self.log, self.said, self.home = [], [], []
        locked = unittest.mock.patch.object(channels, "lock_for_owner", side_effect=lambda _settings, name, _text, _about: self.log.append(("lock", name)))
        locked.start()
        self.addCleanup(locked.stop)

    def channels(self, vault, live, lost, old):
        """Args:
            vault: the vault.
            live: state of each channel by its name.
            lost: the same for channels of which only the backup is left.
            old: the backups in the old wallet file.

        Returns:
            The channels under test, and the fake Lightning in them.
        """
        lightning = FakeLightning(live, lost, self.log)
        purse = SimpleNamespace(settings=self.settings(), vault=vault, engines={"bitcoin": FakeEngine(lightning, old)})
        return channels.Channels(purse, self.said.append, lambda: self.home.append("home")), lightning

    def run_once(self, found):
        with found.online("record", "way"):
            self.log.append(("work", None))

    def steps(self):
        return [step for step, _ in self.log]

    def test_an_old_file_never_goes_online(self):
        vault = FakeVault(**{"lightning-turn": "7"})
        found, _ = self.channels(vault, {}, {}, {OTHER: "old backup"})
        self.run_once(found)
        self.assertLess(self.steps().index("forget"), self.steps().index("online"))
        self.assertEqual({OTHER: "old backup"}, json.loads(vault.held["lightning-channels"]))
        self.assertIn(("ask", OTHER), self.log)
        self.log.clear()
        self.run_once(found)
        self.assertNotIn("forget", self.steps())

    def test_the_file_of_a_program_that_had_to_be_killed_never_goes_online(self):
        found, _ = self.channels(FakeVault(), {}, {}, {})
        found.turn.begin_use()
        found.engine.ended_well = False
        self.run_once(found)
        self.assertNotIn("forget", self.steps())
        self.log.clear()
        self.run_once(found)
        self.assertLess(self.steps().index("forget"), self.steps().index("online"))

    def test_a_vault_that_lost_its_number_makes_the_box_an_old_one(self):
        (self.folder / "turn.json").write_text(json.dumps({"number": 7, "ended": True}), encoding="utf-8")
        found, _ = self.channels(FakeVault(), {}, {}, {OTHER: "old backup"})
        self.run_once(found)
        self.assertLess(self.steps().index("forget"), self.steps().index("online"))
        self.assertEqual(8, found.turn.number())

    def test_nothing_is_paid_while_a_channel_has_no_backup(self):
        vault = FakeVault(**{"lightning-turn": "0"})
        found, _ = self.channels(vault, {POINT: "OPEN"}, {}, {})
        found.turn.begin_use()
        with unittest.mock.patch.object(vault, "put", side_effect=problem.Refused("the vault is down")), self.assertRaises(problem.Refused):
            self.run_once(found)
        self.assertNotIn("work", self.steps())
        self.run_once(found)
        self.assertEqual({POINT: f"backup of {POINT}"}, json.loads(vault.held["lightning-channels"]))
        self.assertLess(self.log.index(("lock", "channel-aaaaaaaa")), self.log.index(("work", None)))

    def test_the_check_of_the_backups_is_what_stops_the_payment(self):
        vault = FakeVault(**{"lightning-turn": "0"})
        found, _ = self.channels(vault, {POINT: "OPEN"}, {}, {})
        with unittest.mock.patch.object(channels.Channels, "look_after"):
            self.run_once(found)
        self.assertIn("work", self.steps())
        self.assertNotIn("lightning-channels", vault.held)

    def test_a_lost_channel_is_asked_for_until_its_money_is_home(self):
        vault = FakeVault(**{"lightning-turn": "0", "lightning-channels": json.dumps({OTHER: "kept"})})
        found, lightning = self.channels(vault, {}, {}, {})
        lightning.answers = False
        self.run_once(found)
        self.assertIn("does not answer", self.said[-1])
        lightning.answers = True
        self.run_once(found)
        self.assertIn("asks the other side", self.said[-1])
        lightning.spent.add(OTHER)
        self.log.clear()
        self.run_once(found)
        self.assertNotIn("ask", self.steps())
        self.assertIn(OTHER, vault.held["lightning-channels"])
        lightning.settled.add(OTHER)
        self.run_once(found)
        self.assertEqual("{}", vault.held["lightning-channels"])
        self.assertTrue(self.home)

    def test_no_channel_is_opened_above_the_highest_sum(self):
        vault = FakeVault()
        found, lightning = self.channels(vault, {OTHER: "OPEN"}, {}, {})
        purse = SimpleNamespace(online=lambda _coin: self.whole(lightning))
        with self.assertRaisesRegex(problem.Refused, "At most 0.01 BTC"):
            found.open(purse, self.order(amount="0.0041"))
        self.assertNotIn("open", self.steps())
        found.open(purse, self.order())
        self.assertEqual({POINT: f"backup of {POINT}"}, json.loads(vault.held["lightning-channels"]))

    def test_a_channel_needs_the_right_asker_and_a_second_one_a_word(self):
        vault = FakeVault()
        found, lightning = self.channels(vault, {}, {}, {})
        purse = SimpleNamespace(online=lambda _coin: self.whole(lightning))
        with self.assertRaises(problem.Refused):
            found.open(purse, self.order(asked_by="matrix:@helper:example.org"))
        found.open(purse, self.order())
        with self.assertRaisesRegex(problem.Refused, "--second"):
            found.open(purse, self.order(amount="0.002"))
        self.assertEqual(1, self.steps().count("open"))
        found.open(purse, self.order(amount="0.002", second=True))
        self.assertEqual(2, self.steps().count("open"))

    @staticmethod
    def order(**new):
        return SimpleNamespace(**{"node": "node", "amount": "0.004", "asked_by": "walle", "second": False, **new})

    @contextmanager
    def whole(self, lightning):
        yield lightning


if __name__ == "__main__":
    unittest.main()
