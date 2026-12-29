import os
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

from tests.skills.wallet._wallet import part
from tests.skills.wallet.practice import _town
from tests.skills.wallet.practice.plays import _handshake, _lightning, _way

way, problem = part("way"), part("problem")
BLOCK_REWARD, FEE = 2000, 0.0028
HOUR = 3600


class Town:
    def __init__(self):
        self.places = []
        self.open_fees = 0
        self.given = 0
        self.passed = []

    def start(self, place, *_, **__):
        self.places.append(place)

    def lose(self, place):
        self.places.remove(place)

    def leave_only(self, place, friend):
        """Args:
            place: a computer that leaves the network of this town.
            friend: the only computer it can still reach.
        """

    def on(self, place, *command):
        said = " ".join(self.passed) if place == "tor" else self.bank(*command[2:])
        return SimpleNamespace(stdout=said)

    def bank(self, job, *more):
        """Args:
            job: what bank.sh shall do. A new block takes the fees of all open payments.
            more: with give the address, with mine the number of blocks.

        Returns:
            What it says.
        """
        match job, *more:
            case "give", _:
                self.given = BLOCK_REWARD + self.open_fees
                self.open_fees = 0
            case "mine", blocks:
                self.open_fees = 0 if int(blocks) else self.open_fees
            case ("address",):
                return "rs1bank"
            case _:
                raise ValueError(job)
        return "OK"


class Box:
    """Args:
        town: where the box stands.
        folder: where it keeps the mark of the VPN.
    """

    def __init__(self, town, folder):
        self.town = town
        self.said = ""
        self.settings = SimpleNamespace(tor=None, vpn_mark=folder / "mark")
        self.vpn(True)

    def vpn(self, runs):
        if runs:
            self.settings.vpn_mark.touch()
        else:
            self.settings.vpn_mark.unlink()

    def set(self, tor):
        self.settings.tor = tor

    def run(self, program, *_):
        """Args:
            program: grep reads the lines to other computers, touch makes the mark of the VPN an hour old.
        """
        if program == "touch":
            self.vpn(True)
            os.utime(self.settings.vpn_mark, (time.time() - HOUR,) * 2)
        return SimpleNamespace(stdout="Tcp: ActiveOpens\nTcp: 0\n")

    def wallet(self, job, *_):
        """Args:
            job: what walle-wallet shall do.

        Returns:
            The finished process. The program itself decides whether there is a way to the server.
        """
        try:
            with unittest.mock.patch.object(way, "tor_runs", lambda _: "tor" in self.town.places):
                found = way.find_way(self.settings)
        except problem.NoWay as no:
            self.said = str(no)
            return SimpleNamespace(returncode=1)
        if found.tor:
            self.town.passed.append("server:50001")
        self.said = self.answer(job)
        return SimpleNamespace(returncode=0)

    def answer(self, job):
        if job == "send":
            self.town.open_fees += FEE
        look = f"0.01 BTC and {self.town.given:.10g} HNS are there."
        return {"look": look, "address": "Address handshake rs1box", "pay": "Payment 1:", "open": "OK", "send": "OK"}[job]


class InOneTown:
    @classmethod
    def setUpClass(cls):
        cls.town = Town()

    def new_box(self, *_):
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        return Box(self.town, Path(place.name))

    funded_box = new_box

    def open_wallet(self, box, coin):
        self.done(box, "open", coin)


class Way(InOneTown, _way.Way):
    def test_the_tor_of_one_play_is_gone_in_the_next(self):
        self.test_with_tor_the_server_is_reached_through_tor_only()
        self.doCleanups()
        self.test_without_vpn_and_tor_no_server_is_asked()


class Names(InOneTown, _handshake.Names):
    def test_an_open_payment_of_one_play_adds_nothing_to_the_block_of_the_next(self):
        self.pay(self.box_with_money(), self.bank("address"), "1")
        self.box_with_money()


class Lightning(InOneTown, _lightning.Channels):
    def mine(self, blocks):
        self.height += blocks

    def confirmed(self):
        """Returns:
            What is safe, in BTC. The wallet sends its last payment at the third question, so only a later block holds it.
        """
        self.asked.append(self.height)
        return 0.024 if self.asked[2:] and self.height > self.asked[2] else 0.01

    def test_money_that_is_sent_late_still_finds_a_block(self):
        self.height, self.asked = 0, []
        with unittest.mock.patch.object(_town, "WAIT", 10):
            self.wait_for_money(self.confirmed, 0.0235)
        self.assertEqual(4, len(self.asked))


if __name__ == "__main__":
    unittest.main()
