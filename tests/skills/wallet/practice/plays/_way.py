import unittest

from tests.skills.wallet.practice._town import IMAGE, Play

TOR = "9050"


class Way(Play):
    network = True

    def test_without_vpn_and_tor_no_server_is_asked(self):
        box = self.funded_box("0.01")
        box.vpn(False)
        box.set(tor=f"tor:{TOR}")
        before = self.lines_out(box)
        for command in (("look",), ("address", "bitcoin"), ("pay", "bitcoin", "bcrt1q", "1", "a sensor", "--asked-by", "walle")):
            self.refused(box, *command)
        self.assertIn("Neither the VPN nor Tor", self.refused(box, "look"))
        self.assertEqual(before, self.lines_out(box))
        box.run("touch", "--date", "1 hour ago", "/run/walle-vpn")
        self.assertIn("Neither the VPN nor Tor", self.refused(box, "look"))
        self.assertEqual(before, self.lines_out(box))

    @staticmethod
    def lines_out(box):
        """Args:
            box: the box of walle.

        Returns:
            How many lines to another computer it has begun so far.
        """
        names, counts = (line.split() for line in box.run("grep", "^Tcp:", "/proc/net/snmp").stdout.splitlines())
        return int(counts[names.index("ActiveOpens")])

    def test_with_tor_the_server_is_reached_through_tor_only(self):
        box = self.funded_box("0.01")
        self.town.start("tor", IMAGE, command=["python3", "-I", "/practice/owner/_tor.py", TOR])
        box.set(tor=f"tor:{TOR}")
        self.town.leave_only("box", "tor")
        self.assertIn("0.01 BTC", self.done(box, "look"))
        self.assertEqual({"server:50001"}, set(self.town.on("tor", "cat", "/practice/passed").stdout.split()))


if __name__ == "__main__":
    unittest.main()
