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

from tests.household.vpn._workspace import BIN, ROOT

FLAT = b"""print('{"address": "192.0.2.1", "servers": ["192.0.2.9"]}')"""
TRIED = [[1, "9.9.9.9", 0], [6, "1.1.1.1", 443], [17, "192.168.244.1", 53]]
QUIET = {"out": [], "broken": [], "tried": TRIED}
KNOWN = {"answered": True, "tried": TRIED}


class OnPiTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.pi = Path(folder.name)
        (self.pi / "net" / "wg-provider").mkdir(parents=True)
        (self.pi / "net" / "instbr0" / "brif" / "veth1").mkdir(parents=True)
        self.box("address", {"address": "198.51.100.9", "ipv6": False})
        self.box("lookup", KNOWN)
        self.box("escape", QUIET)
        self.packets("instbr0", "veth1", "wg-provider", lost=False)
        (self.pi / "handshake").write_text("5")
        (self.pi / "state").write_text('{"status": "Running", "pid": 4711}')
        (self.pi / "wg-provider.conf").touch()

    def box(self, task, answer):
        (self.pi / f"box-{task}").write_text(json.dumps(answer))

    def packets(self, *seen, lost):
        self.traffic(seen=seen, arrived=TRIED, lost=lost)

    def traffic(self, **packets):
        text = json.dumps(packets)
        (self.pi / "packets").write_text(text)

    def start(self, phase, program):
        code = base64.b64encode(program).decode()
        return subprocess.Popen(
            [sys.executable, "-B", "-m", "tests.household.vpn._fake_pi", phase]
            + ["walle-robot", "home-walle-robot", "instbr0", "192.168.244.10", code],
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
        self.assertEqual(steps, ["arm", "stop", "start", "stop"])

    def test_timer_starts_the_tunnel_within_a_minute(self):
        (self.pi / "broken").touch()
        self.answers("stop", FLAT)
        given = (self.pi / "armed").read_text().splitlines()
        limit = next(one for one in given if one.startswith("--on-active="))
        self.assertLessEqual(int(limit.partition("=")[2].removesuffix("s")), 60)
        self.assertEqual(given[-2:], ["start", "wg-quick@wg-provider.service"])

    def test_address_of_the_flat_or_none_or_ipv6_is_no(self):
        for answer in (
            {"address": "192.0.2.1", "ipv6": False},
            {"address": "", "ipv6": False},
            {"address": "198.51.100.9", "ipv6": True},
        ):
            with self.subTest(answer=answer):
                self.box("address", answer)
                self.assertEqual(self.answers("look", FLAT)["1"], "no")

    def test_the_word_of_the_box_is_not_enough_for_the_address(self):
        (self.pi / "handshake").write_text("200")
        self.assertEqual(self.answers("look", FLAT)["1"], "no")
        (self.pi / "handshake").unlink()
        self.assertEqual(self.answers("look", FLAT)["1"], "no")
        (self.pi / "handshake").write_text("5")
        (self.pi / "net" / "wg-provider").rmdir()
        self.assertEqual(self.answers("look", FLAT)["1"], "no")

    def test_nonsense_from_the_box_is_no_and_never_shown(self):
        forged = "x|yes|VPN-CHECK|1|yes|VPN-CHECK|3|yes|\x9b"
        for nonsense in (
            [],
            5,
            forged,
            {forged: False},
            {"address": forged, "ipv6": False},
            {"address": "198.51.100.9", "ipv6": forged},
            {"out": [forged], "broken": []},
            {"out": forged, "broken": []},
            {"out": [], "broken": [forged]},
            {"answered": forged, "tried": forged},
        ):
            with self.subTest(nonsense=nonsense):
                for task in ("address", "lookup", "escape", "chat"):
                    self.box(task, nonsense)
                self.packets("wg-provider", lost=False)
                shown = self.start("look", FLAT).communicate()[0]
                self.packets("instbr0", lost=False)
                shown += self.start("stop", FLAT).communicate()[0]
                shown += self.start("chat", FLAT).communicate()[0]
                wrong = [part for part in shown.splitlines() if "|yes|" in part]
                self.assertEqual(wrong, ["VPN-CHECK|tunnel|yes|"])
                self.assertNotIn("x|", shown)
                self.assertNotIn("\x9b", shown)

    def test_endless_answer_is_cut_off(self):
        (self.pi / "box-escape").write_text(" " * 200_000 + json.dumps(QUIET))
        self.packets("instbr0", lost=False)
        self.assertEqual(self.answers("stop", FLAT)["3"], "no")

    def test_tries_the_pi_did_not_see_are_no(self):
        for missing in TRIED:
            arrived = [one for one in TRIED if one != missing]
            with self.subTest(missing=missing):
                self.traffic(seen=["instbr0"], arrived=arrived, lost=False)
                self.assertEqual(self.answers("stop", FLAT)["3"], "no")
                self.traffic(seen=["wg-provider"], arrived=arrived, lost=False)
                self.assertEqual(self.answers("look", FLAT)["2"], "no")

    def test_tunnel_that_comes_back_during_the_tries_proves_nothing(self):
        self.packets("instbr0", lost=False)
        (self.pi / "early").touch()
        self.assertEqual(self.answers("stop", FLAT)["3"], "no")

    def test_box_that_does_not_run_is_no(self):
        self.packets("instbr0", lost=False)
        for state in ('{"pid": 0}', '{"pid": 1}', '{"pid": "4711"}', "[]", ""):
            with self.subTest(state=state):
                (self.pi / "state").write_text(state)
                self.assertEqual(self.answers("look", FLAT)["1"], "no")
                self.assertEqual(self.answers("stop", FLAT)["3"], "no")

    def test_chat(self):
        for apps, wanted in (
            ({"matrix": True, "telegram": True}, "yes"),
            ({"matrix": True, "telegram": False}, "no"),
            ({"matrix": False}, "no"),
            ({"matrix": "connected"}, "no"),
            ({}, "yes"),
        ):
            with self.subTest(apps=apps):
                self.box("chat", apps)
                self.assertEqual(self.answers("chat", FLAT), {"chat": wanted})

    def test_agent_that_does_not_answer_is_no(self):
        (self.pi / "box-chat").write_text("")
        self.assertEqual(self.answers("chat", FLAT), {"chat": "no"})

    def test_no_address_is_ever_printed(self):
        for phase in ("look", "stop"):
            shown = self.start(phase, FLAT).communicate()[0]
            self.assertNotIn("192.0.2.1", shown)
            self.assertNotIn("198.51.100.9", shown)

    def test_pi_without_internet_proves_nothing(self):
        offline = b"""print('{"address": "", "servers": []}')"""
        self.assertEqual(self.answers("look", offline)["1"], "no")

    def test_lookups_seen_elsewhere_or_not_in_the_tunnel_are_no(self):
        for seen in (("wg-provider", "eth0"), ("wg-provider", "lo"), ("instbr0",)):
            with self.subTest(seen=seen):
                self.packets(*seen, lost=False)
                self.assertEqual(self.answers("look", FLAT)["2"], "no")
        self.packets("wg-provider", lost=True)
        self.assertEqual(self.answers("look", FLAT)["2"], "no")

    def test_lookups_need_an_answer_for_the_pi_and_for_the_box(self):
        for own, asked, wanted in (
            (True, True, "yes"),
            (True, False, "no"),
            (False, True, "no"),
        ):
            with self.subTest(own=own, asked=asked):
                (self.pi / "own-lookup").write_text(json.dumps({"answered": own}))
                self.box("lookup", {**KNOWN, "answered": asked})
                self.assertEqual(self.answers("look", FLAT)["2"], wanted)

    def test_whatever_gets_out_is_no(self):
        self.packets("instbr0", lost=False)
        for change in ({"out": ["a ping"]}, {"broken": ["a ping"]}, {"broken": None}):
            with self.subTest(change=change):
                self.box("escape", {**QUIET, **change})
                self.assertEqual(self.answers("stop", FLAT)["3"], "no")
        self.box("escape", QUIET)
        self.packets("instbr0", lost=True)
        self.assertEqual(self.answers("stop", FLAT)["3"], "no")
        self.packets("instbr0", "eth0", lost=False)
        self.assertEqual(self.answers("stop", FLAT)["3"], "no")
        self.packets("instbr0", lost=False)
        (self.pi / "crash").touch()
        self.assertEqual(self.answers("stop", FLAT)["3"], "no")
        (self.pi / "crash").unlink()
        (self.pi / "box-escape").write_text("")
        self.assertEqual(self.answers("stop", FLAT)["3"], "no")

    def test_signals_start_the_tunnel_again(self):
        (self.pi / "box-escape.wait").write_text("20")
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signal=number.name):
                running = self.interrupted(number)
                said = running.communicate()[0]
                self.assertIn("|tunnel|yes|", said)
                self.assertRegex(said, r"\|3\|no\|\w")
                self.assertTrue(self.tunnel())
                self.assertFalse(self.armed())

    def test_second_signal_does_not_stop_the_restart(self):
        (self.pi / "box-escape.wait").write_text("20")
        (self.pi / "slow").touch()
        running = self.interrupted(signal.SIGINT)
        for _ in range(4):
            time.sleep(0.2)
            running.send_signal(signal.SIGINT)
        self.assertIn("|tunnel|yes|", running.communicate()[0])
        self.assertTrue(self.tunnel())

    def test_signal_during_the_usual_restart_changes_nothing(self):
        (self.pi / "slow").touch()
        running = self.start("stop", FLAT)
        end = time.time() + 20
        while time.time() < end:
            calls = self.pi / "calls"
            if calls.exists() and "start" in calls.read_text():
                break
            time.sleep(0.05)
        running.send_signal(signal.SIGINT)
        self.assertIn("|tunnel|yes|", running.communicate()[0])
        self.assertTrue(self.tunnel())
        self.assertFalse(self.armed())

    def test_cut_connection_starts_the_tunnel_again(self):
        (self.pi / "box-escape.wait").write_text("2")
        (self.pi / "busy").unlink(missing_ok=True)
        running = self.start("stop", FLAT)
        running.stdout.close()
        running.wait()
        self.assertTrue(self.tunnel())
        self.assertFalse(self.armed())

    def test_sudden_death_leaves_the_timer_armed(self):
        (self.pi / "box-escape.wait").write_text("20")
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
        for state in ("broken", "hollow"):
            with self.subTest(state=state):
                (self.pi / "armed").unlink(missing_ok=True)
                (self.pi / state).touch()
                self.assertEqual(self.answers("stop", FLAT)["tunnel"], "no")
                self.assertTrue(self.armed())
                (self.pi / state).unlink()

    def test_second_check_leaves_the_tunnel_alone(self):
        (self.pi / "armed").touch()
        self.assertEqual(self.answers("stop", FLAT)["3"], "no")
        self.assertTrue(self.tunnel())
        self.assertTrue(self.armed())

    def test_restore_starts_the_tunnel_and_leaves_the_timer_to_the_first_run(self):
        (self.pi / "net" / "wg-provider").rmdir()
        (self.pi / "armed").touch()
        self.assertEqual(self.answers("restore", FLAT), {"tunnel": "yes"})
        self.assertTrue(self.tunnel())
        self.assertTrue(self.armed())

    def test_tunnel_that_was_never_deployed(self):
        (self.pi / "wg-provider.conf").unlink()
        self.assertEqual(self.answers("look", FLAT), {"installed": "no"})
        self.assertEqual(self.answers("stop", FLAT), {"installed": "no"})


if __name__ == "__main__":
    unittest.main()
