import base64
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from tests.vpn.workspace import ROOT

BIN = ROOT / "tests" / "vpn" / "bin"
FLAT = b"""print('{"address": "192.0.2.1", "ipv6": false}')"""
QUIET = {"out": [], "broken": []}


class OnPiTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.pi = Path(folder.name)
        (self.pi / "net" / "wg-provider").mkdir(parents=True)
        (self.pi / "net" / "instbr0" / "brif" / "veth1").mkdir(parents=True)
        self.box("address", {"address": "198.51.100.9", "ipv6": False})
        self.box("lookup", True)
        self.box("escape", QUIET)
        self.packets("instbr0", "veth1", "wg-provider", lost=False)
        (self.pi / "handshake").write_text("5")

    def box(self, task, answer):
        (self.pi / f"box-{task}").write_text(json.dumps(answer))

    def packets(self, *seen, lost):
        text = json.dumps({"seen": seen, "lost": lost})
        (self.pi / "packets").write_text(text)

    def start(self, phase, program):
        code = base64.b64encode(program).decode()
        return subprocess.Popen(
            [sys.executable, "-m", "tests.vpn.fake_pi", phase]
            + ["walle-robot", "home-walle-robot", "instbr0", code],
            cwd=ROOT,
            env={
                "PATH": f"{BIN}:{os.environ['PATH']}",
                "FAKE_PI": str(self.pi),
                "PYTHONPATH": os.pathsep.join(sys.path),
            },
            stdout=subprocess.PIPE,
            text=True,
        )

    def answers(self, phase, program):
        lines = self.start(phase, program).communicate()[0].splitlines()
        return {line.split("|")[1]: line.split("|")[2] for line in lines}

    def calls(self):
        return (self.pi / "calls").read_text().splitlines()

    def tunnel(self):
        return (self.pi / "net" / "wg-provider").exists()

    def armed(self):
        return (self.pi / "armed").exists()

    def test_all_good(self):
        self.assertEqual(self.answers("look", FLAT), {"1": "yes", "2": "yes"})
        self.packets("instbr0", "veth1", lost=False)
        self.assertEqual(self.answers("stop", FLAT), {"3": "yes", "tunnel": "yes"})
        self.assertTrue(self.tunnel())
        self.assertFalse(self.armed())

    def test_timer_is_armed_before_the_tunnel_stops(self):
        self.answers("stop", FLAT)
        steps = [call.split()[0] for call in self.calls()]
        self.assertEqual(steps, ["cat", "arm", "stop", "start", "stop"])

    def test_address_of_the_flat_or_none_or_ipv6_is_no(self):
        for answer in (
            {"address": "192.0.2.1", "ipv6": False},
            {"address": "", "ipv6": False},
            {"address": "198.51.100.9", "ipv6": True},
        ):
            with self.subTest(answer=answer):
                self.box("address", answer)
                self.assertEqual(self.answers("look", FLAT)["1"], "no")

    def test_no_address_is_ever_printed(self):
        for phase in ("look", "stop"):
            shown = self.start(phase, FLAT).communicate()[0]
            self.assertNotIn("192.0.2.1", shown)
            self.assertNotIn("198.51.100.9", shown)

    def test_pi_without_internet_proves_nothing(self):
        offline = b"""print('{"address": "", "ipv6": false}')"""
        self.assertEqual(self.answers("look", offline)["1"], "no")

    def test_lookups_seen_elsewhere_or_not_in_the_tunnel_are_no(self):
        for seen in (("wg-provider", "eth0"), ("wg-provider", "lo"), ("instbr0",)):
            with self.subTest(seen=seen):
                self.packets(*seen, lost=False)
                self.assertEqual(self.answers("look", FLAT)["2"], "no")
        self.packets("wg-provider", lost=True)
        self.assertEqual(self.answers("look", FLAT)["2"], "no")
        self.packets("wg-provider", lost=False)
        self.box("lookup", False)
        self.assertEqual(self.answers("look", FLAT)["2"], "no")

    def test_whatever_gets_out_is_no(self):
        self.packets("instbr0", lost=False)
        self.box("escape", {"out": ["a ping"], "broken": []})
        self.assertEqual(self.answers("stop", FLAT)["3"], "no")
        self.box("escape", {"out": [], "broken": ["a ping"]})
        self.assertEqual(self.answers("stop", FLAT)["3"], "no")
        self.box("escape", QUIET)
        self.packets("instbr0", "eth0", lost=False)
        self.assertEqual(self.answers("stop", FLAT)["3"], "no")
        (self.pi / "box-escape").write_text("")
        self.packets("instbr0", lost=False)
        self.assertEqual(self.answers("stop", FLAT)["3"], "no")

    def test_signals_start_the_tunnel_again(self):
        (self.pi / "box-escape.wait").touch()
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signal=number.name):
                running = self.interrupted(number)
                self.assertIn("|tunnel|yes|", running.communicate()[0])
                self.assertTrue(self.tunnel())
                self.assertFalse(self.armed())

    def test_sudden_death_leaves_the_timer_armed(self):
        (self.pi / "box-escape.wait").touch()
        self.interrupted(signal.SIGKILL).communicate()
        self.assertFalse(self.tunnel())
        self.assertTrue(self.armed())

    def interrupted(self, number):
        (self.pi / "busy").unlink(missing_ok=True)
        running = self.start("stop", FLAT)
        end = time.time() + 20
        while not (self.pi / "busy").exists() and time.time() < end:
            time.sleep(0.05)
        self.assertFalse(self.tunnel())
        running.send_signal(number)
        return running

    def test_tunnel_that_does_not_start_keeps_the_timer(self):
        (self.pi / "broken").touch()
        self.assertEqual(self.answers("stop", FLAT)["tunnel"], "no")
        self.assertTrue(self.armed())

    def test_second_check_leaves_the_tunnel_alone(self):
        (self.pi / "armed").touch()
        self.assertEqual(self.answers("stop", FLAT)["3"], "no")
        self.assertTrue(self.tunnel())
        self.assertTrue(self.armed())

    def test_restore_starts_the_tunnel_and_ends_the_timer(self):
        (self.pi / "net" / "wg-provider").rmdir()
        (self.pi / "armed").touch()
        self.assertEqual(self.answers("restore", FLAT), {"tunnel": "yes"})
        self.assertTrue(self.tunnel())
        self.assertFalse(self.armed())

    def test_tunnel_that_was_never_deployed(self):
        (self.pi / "missing").touch()
        self.assertEqual(self.answers("look", FLAT), {"installed": "no"})
        self.assertEqual(self.answers("stop", FLAT), {"installed": "no"})


if __name__ == "__main__":
    unittest.main()
