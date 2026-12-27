import json
import subprocess
import unittest

from tests.skills.wallet.practice._town import IMAGE, Play, docker, line_of, wait_for

PURPOSE = ("a name plate", "--asked-by", "walle")
BLOCK = "2000 HNS"
HEARD, TOR = "/practice/heard", "9050"
DOOR = "0100007F:36D7"


class Names(Play):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.town.start("bank", IMAGE, command=["bash", "/source/box/bank.sh", "run", "0.0.0.0"])
        cls.town.on("bank", "bash", "/source/box/bank.sh", "begin")
        found = docker("inspect", "--format", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", f"{cls.town.name}-bank")
        cls.node = f"{found.stdout.strip()}:14038"

    def bank(self, *command):
        return self.town.on("bank", "bash", "/source/box/bank.sh", *command).stdout.strip()

    def new_box(self):
        box = super().new_box()
        box.set(handshake={"network": "regtest", "server": self.node, "confirmations": 1, "a_day": "10000"})
        return box

    def box_with_money(self):
        """Returns:
            A box with an open wallet and one block of play coins in it.
        """
        box = self.new_box()
        self.open_wallet(box, "handshake")
        self.bank("give", self.done(box, "address", "handshake").split()[2])
        self.assertIn(BLOCK, self.done(box, "look"))
        return box

    def pay(self, box, address, amount):
        number = self.number(box, "handshake", address, amount, *PURPOSE)
        self.done(box, "send", number)
        return number

    def got(self, before):
        """Args:
            before: what the bank had.

        Returns:
            What it has more now, without the coins of new blocks.
        """
        return round(float(self.bank("balance")) - before, 6)


class Money(Names):
    def test_the_owner_opens_the_copy_and_only_then_an_address_is_shown(self):
        box = self.new_box()
        said = self.done(box, "open", "handshake")
        record = json.loads(box.in_vault("handshake-words"))
        self.assertNotIn(record["first"], said)
        self.assertNotIn("rs1", self.refused(box, "address", "handshake"))
        letter = self.letter(box, "handshake-words")
        self.assertIn("Coin: handshake", letter)
        self.done(box, "open", "handshake")
        self.assertEqual(record, json.loads(box.in_vault("handshake-words")))
        self.done(box, "opened", "handshake", self.owner.first_handshake_address(line_of(letter, "Words")))

    def test_a_donation_arrives_and_walle_pays_once(self):
        box = self.box_with_money()
        shop, before = self.bank("address"), float(self.bank("balance"))
        box.copy_state()
        number = self.number(box, "handshake", shop, "12.5", *PURPOSE)
        self.assertEqual(0, self.got(before))
        self.done(box, "send", number)
        self.assertIn("already", self.done(box, "send", number))
        self.assertEqual(12.5, self.got(before))
        self.assertIn("I paid 12.5 HNS for: a name plate", box.chat()[-1])
        self.assertNotIn(shop, box.chat()[-1])
        self.assertEqual(1, sum(BLOCK in line for line in box.chat()))

    def order(self, box):
        """Args:
            box: a box with money.

        Returns:
            The number of a payment that is prepared, and what the shop has before it. The state of the box is copied then.
        """
        shop, before = self.bank("address"), float(self.bank("balance"))
        number = self.number(box, "handshake", shop, "3", *PURPOSE)
        box.copy_state()
        return number, before

    def test_the_same_number_pays_once_also_after_an_old_copy_of_the_box(self):
        box = self.box_with_money()
        number, before = self.order(box)
        self.done(box, "send", number)
        self.assertEqual(3, self.got(before))
        self.bank("mine", "1")
        before = float(self.bank("balance"))
        box.go_back()
        self.done(box, "send", number)
        self.bank("mine", "1")
        self.assertLess(self.got(before), 2001)

    def test_a_payment_that_no_block_holds_yet_is_not_paid_twice(self):
        box = self.box_with_money()
        self.bank("give", self.done(box, "address", "handshake").split()[2])
        self.done(box, "look")
        number, before = self.order(box)
        self.done(box, "send", number)
        box.go_back()
        self.assertIn("do not know", self.refused(box, "send", number))
        self.assertEqual(3, self.got(before))

    def test_two_payments_like_each_other_both_go_out(self):
        box = self.box_with_money()
        self.bank("give", self.done(box, "address", "handshake").split()[2])
        self.done(box, "look")
        shop, before = self.bank("address"), float(self.bank("balance"))
        order = ("handshake", shop, "3", *PURPOSE)
        self.done(box, "send", self.number(box, *order))
        self.assertIn("--second", self.refused(box, "pay", *order))
        self.done(box, "send", self.number(box, *order, "--second"))
        self.assertEqual(6, self.got(before))

    def test_what_is_no_order_pays_nothing(self):
        box = self.box_with_money()
        shop, before = self.bank("address"), float(self.bank("balance"))
        bitcoin, real = f"bcrt1q{'q' * 38}", f"hs1q{'q' * 38}"
        self.assertIn("network of Bitcoin", self.refused(box, "pay", "handshake", bitcoin, "1", *PURPOSE))
        self.assertIn("network of Handshake", self.refused(box, "pay", "bitcoin", shop, "1", *PURPOSE))
        self.assertIn("real Handshake", self.refused(box, "pay", "handshake", real, "1", *PURPOSE))
        typo = shop[:-1] + ("q" if shop[-1] != "q" else "p")
        self.assertIn("mistake", self.refused(box, "pay", "handshake", typo, "1", *PURPOSE))
        self.assertIn("too little", self.refused(box, "pay", "handshake", shop, "2000", *PURPOSE))
        self.assertIn("one tenth", self.refused(box, "pay", "handshake", shop, "0.001", *PURPOSE))
        self.assertEqual(0, self.got(before))


class Recovery(Names):
    def test_an_empty_box_finds_the_money_with_the_words_of_the_vault(self):
        box = self.box_with_money()
        self.pay(box, self.bank("address"), "500")
        self.bank("mine", "1")
        self.town.lose("box")
        box.unpack()
        handshake = {"network": "regtest", "server": self.node, "confirmations": 1, "a_day": "10000"}
        box.set(owner_key=self.owner.public, handshake=handshake)
        self.assertIn("1499.", self.done(box, "look"))

    def test_the_interface_listens_in_the_box_only_and_wants_its_key(self):
        box = self.box_with_money()
        docker("pause", f"{self.town.name}-bank")
        with subprocess.Popen(["docker", "exec", f"{self.town.name}-box", "timeout", "40", "walle-wallet", "look"], stdout=subprocess.DEVNULL):
            wait_for(lambda: self.knock(box, "127.0.0.1", 14039) is not None, "the start of the wallet")
            self.assertEqual("401", self.knock(box, "127.0.0.1", 14037))
            self.assertEqual("401", self.knock(box, "127.0.0.1", 14039))
            for port in (14037, 14038, 14039):
                self.assertIsNone(self.knock(box, "box", port))
        docker("unpause", f"{self.town.name}-bank")

    def test_a_stranger_on_the_port_hears_nothing(self):
        box = self.box_with_money()
        box.run("install", "--owner", "nobody", "/dev/null", HEARD)
        docker("exec", "--detach", "--user", "nobody", f"{self.town.name}-box", "python3", "-I", "/practice/strangers/_stranger.py", HEARD, "14037", "14039")
        wait_for(lambda: box.attempt("grep", "--quiet", DOOR, "/proc/net/tcp").returncode == 0, "the start of the stranger")
        box.wallet("look")
        self.assertEqual("", box.run("cat", HEARD).stdout)
        self.assertIn("sits in its place", box.said)

    def test_with_tor_the_node_is_reached_through_tor_only(self):
        box = self.box_with_money()
        self.town.start("tor", IMAGE, command=["python3", "-I", "/practice/owner/_tor.py", TOR])
        box.set(tor=f"tor:{TOR}")
        self.town.leave_only("box", "tor")
        self.assertIn(BLOCK, self.done(box, "look"))
        self.assertEqual({self.node}, set(self.town.on("tor", "cat", "/practice/passed").stdout.split()))

    @staticmethod
    def knock(box, host, port):
        """Args:
            box: the box of walle.
            host: a name of the box.
            port: a port of it.

        Returns:
            What answers there without the key, or None.
        """
        done = box.attempt("python3", "-I", "/practice/strangers/_knock.py", host, str(port))
        return done.stdout or None


if __name__ == "__main__":
    unittest.main()
