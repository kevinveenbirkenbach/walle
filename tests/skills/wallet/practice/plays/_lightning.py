import json
import subprocess
import unittest

from tests.skills.wallet.practice._town import (
    IMAGE,
    OWN_KEY,
    SHARED,
    Desk,
    Play,
    line_of,
    wait_for,
)

PLACE = "/root/partner"
WALLET = "/root/partner/wallet"
FEES = 150000
DEEP = "101"
LATER = "600"
BY_WALLE = ("--asked-by", "walle")


class Partner(Desk):
    """Args:
        town: where the other side of the channel stands.
    """

    def __init__(self, town):
        super().__init__(town, "partner", PLACE)
        town.start("partner", IMAGE)
        self.wake()
        self.call("create", wallet_path=WALLET, password="p")
        self.load()

    def wake(self):
        self.start(lightning_listen="0.0.0.0:9735", use_recoverable_channels=False)

    def load(self):
        self.call("load_wallet", wallet_path=WALLET, password="p")

    def on(self, method, **values):
        return self.call(method, wallet_path=WALLET, **values)

    def sleep(self):
        self.call("stop")
        wait_for(lambda: self.town.try_on("partner", "pgrep", "electrum").returncode != 0, "the sleep of the partner")

    def node(self):
        return f"{self.on('nodeid').partition('@')[0]}@partner:9735"

    def invoice(self, amount):
        return self.on("add_request", amount=amount, memo="play", lightning=True)["lightning_invoice"]

    def channel(self):
        return self.on("list_channels")[-1]


class Channels(Play):
    network = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = Partner(cls.town)

    def box_with_channel(self):
        """Returns:
            A box with an open channel of 0.02 BTC to the partner, and 0.01 BTC beside it.
        """
        box = self.funded_box("0.03")
        self.done(box, "channel", "open", self.partner.node(), "0.02", *BY_WALLE)
        self.mine(6)
        wait_for(lambda: "OPEN" in self.done(box, "channel", "look"), "the opening of the channel")
        return box

    def pay(self, box, amount):
        """Args:
            box: the box of walle.
            amount: what the partner gets over Lightning, in BTC.

        Returns:
            The number of the payment.
        """
        number = self.number(box, "lightning", self.partner.invoice(amount), amount, "a sensor")
        self.done(box, "send", number)
        return number

    def point(self, box):
        kept = box.in_vault("lightning-channels")
        self.assertIsNotNone(kept, "the vault holds no channel backup")
        return next(iter(json.loads(kept)))

    def is_untouched(self, point):
        """Args:
            point: the name of a channel.

        Returns:
            Whether its money still lies in it.
        """
        return self.town.bitcoin("gettxout", *point.split(":")) != ""

    def money(self, box):
        """Args:
            box: the box of walle.

        Returns:
            What lies in the normal wallet, in satoshi.
        """
        found = self.done(box, "look").partition("bitcoin: ")[2].partition(" ")[0]
        return round(float(found) * 10**8)

    def come_home(self, box, point):
        """Args:
            box: a box that lost its channel.
            point: the name of the channel.

        Returns:
            What lies in the normal wallet at the end, in satoshi.
        """
        self.assertIn("asks the other side", self.done(box, "look"))
        wait_for(lambda: not self.is_untouched(point), "the closing")
        self.mine(3)
        self.done(box, "look")
        self.mine(3)
        return self.money(box)

    def wait_for_money(self, confirmed, wanted):
        """Args:
            confirmed: a function that says how much money is safe in the chain, in BTC. The network finds a block before each question.
            wanted: more than this has to be there, in BTC.
        """

        def arrived():
            self.mine(1)
            return confirmed() > wanted

        wait_for(arrived, "the way home of the money")


class Everyday(Channels):
    def test_a_channel_opens_pays_takes_and_closes(self):
        box = self.funded_box("0.05")
        node = self.partner.node()
        self.assertIn("At most", self.refused(box, "channel", "open", node, "0.031", *BY_WALLE))
        self.assertIn("owner", self.refused(box, "channel", "open", node, "0.02", "--asked-by", "matrix:@helper:example.org"))
        self.done(box, "channel", "open", node, "0.02", *BY_WALLE)
        self.assertIn("0.02 BTC", box.chat()[-1])
        self.assertIn("make wallet-copies", box.chat()[-1])
        self.assertIn("--second", self.refused(box, "channel", "open", node, "0.005", *BY_WALLE))
        point = self.point(box)
        found = box.attempt("cat", f"{SHARED}/walle-wallet-practice-channel-{point[:8]}.age")
        self.assertEqual(0, found.returncode, "no channel backup lies there for the owner")
        copy = found.stdout
        self.assertIsNone(self.owner.unlock(copy, self.owner.other_key()[0]))
        self.assertEqual(json.loads(box.in_vault("lightning-channels"))[point], line_of(self.owner.unlock(copy, OWN_KEY), "Backup"))
        self.mine(6)
        invoice = self.partner.invoice("0.002")
        self.assertIn("not the amount", self.refused(box, "pay", "lightning", invoice, "0.003", "a sensor", "--asked-by", "walle"))
        number = self.number(box, "lightning", invoice, "0.002", "a sensor")
        self.done(box, "send", number)
        self.assertIn("already", self.done(box, "send", number))
        self.assertEqual(200000, self.partner.channel()["local_balance"])
        self.assertNotIn(invoice, box.chat()[-1])
        self.assertIn("a sensor", box.chat()[-1])
        self.take(box)
        self.close(box, point)

    def take(self, box):
        """Args:
            box: the box of walle. The partner pays an invoice of it.
        """
        with subprocess.Popen(
            ["docker", "exec", f"{self.town.name}-box", "walle-wallet", "ask", "0.001", "thanks"], stdout=subprocess.PIPE, text=True
        ) as asking:
            invoice = asking.stdout.readline().split()[-1]
            self.assertTrue(self.partner.on("lnpay", invoice=invoice, password="p")["success"])
            self.assertIn("arrived", asking.stdout.read())
        self.done(box, "look")
        self.assertEqual(1, sum("donation arrived: 0.001 BTC" in line for line in box.chat()))

    def close(self, box, point):
        """Args:
            box: the box of walle.
            point: the name of its channel. Both sides close it, and never walle alone.
        """
        self.partner.sleep()
        self.assertIn("other side", self.refused(box, "channel", "close", point[:8]))
        self.assertTrue(self.is_untouched(point))
        self.partner.wake()
        self.partner.load()
        self.done(box, "channel", "close", point[:8])
        self.assertFalse(self.is_untouched(point))
        self.mine(6)
        self.assertGreater(self.money(box), 5000000 - 100000 - FEES)
        self.mine(DEEP)
        self.done(box, "look")
        self.assertEqual("{}", box.in_vault("lightning-channels"))
        self.assertFalse([line for line in box.chat() if "donation" in line and "0.001" not in line and "0.05" not in line])


class Lost(Channels):
    def test_a_lost_box_brings_the_money_home(self):
        box = self.box_with_channel()
        self.pay(box, "0.005")
        point = self.point(box)
        self.town.lose("box")
        box.unpack()
        box.set(owner_key=self.owner.public)
        self.assertGreater(self.come_home(box, point), 3000000 - 500000 - FEES)
        self.mine(DEEP)
        self.done(box, "look")
        self.assertIn("recovery", json.loads(box.in_vault("steps"))["done"]["lightning"])
        self.assertEqual("{}", box.in_vault("lightning-channels"))

    def test_the_owner_brings_the_money_home_without_walle(self):
        box = self.box_with_channel()
        self.pay(box, "0.005")
        point = self.point(box)
        words = line_of(self.letter(box, "bitcoin-words"), "Words")
        backup = line_of(self.letter(box, f"channel-{point[:8]}"), "Backup")
        self.town.lose("box")
        desk = Desk(self.town, "owner", "/root/home")
        desk.start()
        mine = {"wallet_path": "/root/home/wallet"}
        desk.call("restore", text=words, password="o", **mine)
        desk.call("load_wallet", password="o", **mine)
        desk.call("import_channel_backup", encrypted=backup, **mine)
        wait_for(lambda: desk.call("is_synchronized", **mine), "the look into the network")
        desk.call("request_force_close", channel_point=point, password="o", **mine)
        wait_for(lambda: not self.is_untouched(point), "the closing")
        self.wait_for_money(lambda: float(desk.call("getbalance", **mine)["confirmed"]), 0.0235)


class OldCopy(Channels):
    def test_an_old_copy_with_a_payment_on_its_way_publishes_nothing(self):
        box = self.box_with_channel()
        point = self.point(box)
        self.partner.on("enable_htlc_settle", b=False)
        invoice = self.partner.invoice("0.002")
        number = self.number(box, "lightning", invoice, "0.002", "a sensor")
        with subprocess.Popen(["docker", "exec", f"{self.town.name}-box", "walle-wallet", "send", number], stdout=subprocess.PIPE) as sending:
            wait_for(lambda: self.partner.channel()["remote_unsettled_sent"], "the payment on its way")
            box.copy_state()
            self.partner.on("enable_htlc_settle", b=True)
            sending.communicate()
        self.assertEqual(0, sending.returncode)
        self.pay(box, "0.005")
        self.partner.sleep()
        self.mine(LATER)
        box.go_back()
        self.assertIn("does not answer", self.done(box, "look"))
        self.assertTrue(self.is_untouched(point))
        self.partner.wake()
        self.partner.load()
        self.assertGreater(self.come_home(box, point), 3000000 - 700000 - FEES)
        self.assertEqual(700000, self.partner.channel()["local_balance"])


if __name__ == "__main__":
    unittest.main()
