import json
import re
import unittest
from concurrent.futures import ThreadPoolExecutor

from tests.skills.wallet.practice._town import SHARED, STATE, Play

OWNER = "matrix:@owner:example.org"
STRANGER = "matrix:@helper:example.org"
REAL_ADDRESS = "bc1qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq"
COIN = 10**8
PICTURE = f"{SHARED}/walle-wallet-practice-bitcoin.png"


class Money(Play):
    network = True

    def shop(self):
        """Returns:
            A fresh address of a shop in the private network.
        """
        return self.town.bitcoin("getnewaddress")

    def got(self, address):
        """Args:
            address: an address of the shop.

        Returns:
            What arrived there, in satoshi, also what no block holds yet.
        """
        return round(float(self.town.bitcoin("getreceivedbyaddress", address, "0")) * COIN)

    def test_no_address_is_shown_before_the_owner_opened_the_copy(self):
        box = self.new_box()
        self.done(box, "open", "bitcoin")
        self.assertNotIn("bcrt1", self.refused(box, "address", "bitcoin"))

    def test_a_donation_arrives_and_the_owner_hears_of_it_once(self):
        box = self.new_box()
        self.open_wallet(box, "bitcoin")
        one, two = (self.done(box, "address", "bitcoin").split()[2] for _ in range(2))
        self.assertNotEqual(one, two)
        self.assertEqual(f"bitcoin:{two}", box.run("zbarimg", "--raw", "--quiet", PICTURE).stdout.strip())
        self.town.give(one, "0.002")
        self.done(box, "look")
        self.assertEqual([], box.chat())
        self.mine(1)
        box.run("touch", "/practice/chat-is-down")
        self.assertIn("0.002 BTC", self.done(box, "look"))
        self.assertEqual([], box.chat())
        box.run("rm", "/practice/chat-is-down")
        for _ in range(2):
            self.done(box, "look")
        self.assertEqual(["[play money] A donation arrived: 0.002 BTC. Thank you!"], box.chat())

    def test_walle_pays_and_reports(self):
        box = self.funded_box("0.01")
        shop = self.shop()
        number = self.number(box, "bitcoin", shop, "0.003", "a new sensor", "--asked-by", OWNER)
        self.assertIn("The fee is", box.said)
        self.assertEqual(0, self.got(shop))
        said = self.done(box, "send", number)
        self.assertEqual(300000, self.got(shop))
        line = box.chat()[-1]
        self.assertEqual(said.strip(), line)
        fee = re.search(r"The fee was (\S+) BTC", line)[1]
        entry = json.loads(self.town.bitcoin("getmempoolentry", self.town.bitcoin("getrawmempool").split('"')[1]))
        self.assertAlmostEqual(entry["fees"]["base"], float(fee))
        self.assertIn("a new sensor", line)
        self.assertNotIn(shop, line)
        page = box.run("cat", f"{SHARED}/walle-wallet-practice.html").stdout
        self.assertIn("a new sensor", page)
        self.assertIn("play money", page)
        self.assertNotIn(shop, page)

    def test_what_is_no_order_pays_nothing(self):
        box = self.funded_box("0.01")
        shop = self.shop()
        order = ("bitcoin", shop, "0.003", "a new sensor", "--asked-by")
        self.assertIn("purpose", self.refused(box, "pay", "bitcoin", shop, "0.003", " ", "--asked-by", "walle"))
        self.assertIn("owner", self.refused(box, "pay", *order, STRANGER))
        self.assertIn("real Bitcoin", self.refused(box, "pay", "bitcoin", REAL_ADDRESS, "0.003", "a sensor", "--asked-by", "walle"))
        self.assertIn("no address", self.refused(box, "pay", "bitcoin", f"{shop[:-1]}!", "0.003", "a sensor", "--asked-by", "walle"))
        typo = shop[:-1] + ("q" if shop[-1] != "q" else "p")
        self.assertIn("mistake", self.refused(box, "pay", "bitcoin", typo, "0.003", "a sensor", "--asked-by", "walle"))
        self.assertIn("too little", self.refused(box, "pay", "bitcoin", shop, "3", "a sensor", "--asked-by", "walle"))
        self.assertIn("too little", self.refused(box, "pay", "bitcoin", shop, "0.01", "a sensor", "--asked-by", "walle"))
        self.assertIn("one tenth", self.refused(box, "pay", "bitcoin", shop, "0.00001", "a sensor", "--asked-by", "walle"))
        self.assertIn("no payment", self.refused(box, "send", "123456"))
        self.assertEqual("[]", self.town.bitcoin("getrawmempool").replace("\n", ""))

    def test_the_same_number_pays_once_also_after_an_old_copy_of_the_box(self):
        box = self.funded_box("0.01")
        shop = self.shop()
        number = self.number(box, "bitcoin", shop, "0.003", "a sensor")
        box.copy_state()
        self.done(box, "send", number)
        self.assertIn("already", self.done(box, "send", number))
        self.assertEqual(300000, self.got(shop))
        box.go_back()
        self.done(box, "send", number)
        self.assertEqual(300000, self.got(shop))
        self.mine(1)
        box.go_back()
        self.done(box, "send", number)
        self.assertEqual(300000, self.got(shop))

    def test_a_payment_that_was_cut_off_goes_out_once(self):
        box = self.funded_box("0.01")
        shop = self.shop()
        number = self.number(box, "bitcoin", shop, "0.003", "a sensor")
        for seconds in ("1.5", "2", "2.5", "3", "3.5", "4", "5"):
            box.attempt("timeout", "--signal=KILL", seconds, "walle-wallet", "send", number)
        self.done(box, "send", number)
        self.assertEqual(300000, self.got(shop))

    def test_two_payments_at_once_go_out_and_a_twin_does_not(self):
        box = self.funded_box("0.01")
        shops = [self.shop(), self.shop()]
        numbers = [self.number(box, "bitcoin", shop, "0.003", "a sensor") for shop in shops]
        with ThreadPoolExecutor(2) as pool:
            ends = list(pool.map(lambda number: box.attempt("walle-wallet", "send", number), numbers))
        self.assertEqual([0, 0], [end.returncode for end in ends], ends)
        self.assertEqual([300000, 300000], [self.got(shop) for shop in shops])
        twin = ("bitcoin", shops[0], "0.003", "a sensor")
        self.assertIn(numbers[0], self.refused(box, "pay", *twin, "--asked-by", "walle"))
        self.done(box, "send", self.number(box, *twin, "--second"))
        self.assertEqual(600000, self.got(shops[0]))

    def test_an_empty_box_finds_the_money_with_the_words_of_the_vault(self):
        box = self.funded_box("0.01")
        self.town.lose("box")
        box.unpack()
        box.set(owner_key=self.owner.public)
        self.assertIn("0.01 BTC", self.done(box, "look"))
        self.assertIn("lost with the box", box.chat()[-1])
        self.assertIn("1 donations", box.chat()[-1])
        shop = self.shop()
        self.done(box, "send", self.number(box, "bitcoin", shop, "0.003", "a sensor"))
        self.assertEqual(300000, self.got(shop))
        self.assertEqual("", box.run("find", STATE, "-perm", "/o+rw", "-type", "f").stdout)


if __name__ == "__main__":
    unittest.main()
