import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "household" / "vpn"))

import on_pi

from tests.household.vpn import _samples as samples
from tests.household.vpn import _terminal as terminal
from tests.household.vpn._workspace import WorkspaceTest

START = "[yes/no]: "
GOOD = {
    "look": "VPN-CHECK|1|yes|\nVPN-CHECK|2|yes|\n",
    "stop": "VPN-CHECK|3|yes|\nVPN-CHECK|tunnel|yes|\n",
    "chat": "VPN-CHECK|chat|yes|\n",
    "restore": "VPN-CHECK|tunnel|yes|\n",
    "web": "200",
}


class CheckTest(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.pi = self.space.pi
        for name, text in GOOD.items():
            (self.pi / name).write_text(text, encoding="utf-8")
        self.environment = self.space.environment()
        self.run_script("setup.sh", [(START, "no"), (START, "no")], self.file())

    def file(self):
        path = self.space.root / "tunnel.conf"
        path.write_text(samples.proton(samples.key(), samples.key()), encoding="utf-8")
        path.chmod(0o600)
        return str(path)

    def run_script(self, script, answers, *args):
        command = ["bash", f"scripts/household/vpn/{script}", *args]
        return terminal.run(command, self.environment, self.space.root, answers, 60)

    def check(self, *answers):
        return self.run_script("check.sh", [(START, "yes"), *answers])

    def calls(self):
        path = self.pi / "calls"
        return path.read_text().split() if path.exists() else []

    def fails(self, phase, text):
        (self.pi / phase).write_text(text, encoding="utf-8")
        status, shown = self.check()
        self.assertNotEqual(status, 0, shown)
        return shown

    def table(self, shown):
        return dict(re.findall(r"^  ([1-5]) .*  (yes|no)\r?$", shown, re.MULTILINE))

    def test_five_times_yes(self):
        status, shown = self.check()
        self.assertEqual(status, 0, shown)
        self.assertEqual(self.calls(), ["look", "stop", "chat"])
        self.assertEqual(self.table(shown), dict.fromkeys("12345", "yes"))

    def test_it_says_how_long_the_box_is_offline_and_asks_once(self):
        shown = self.check()[1]
        before, _, after = shown.partition(START)
        self.assertNotIn(START, after)
        self.assertNotIn("1/3", before)
        [longest] = re.findall(r"offline for about \d+ seconds, at most (\d+)", before)
        self.assertEqual(int(longest), on_pi.STOP_LIMIT)

    def test_one_no_is_enough_to_fail(self):
        for phase in ("look", "stop", "chat"):
            for number, line in enumerate(GOOD[phase].splitlines()):
                if "tunnel" in line:
                    continue
                with self.subTest(line=line):
                    lines = GOOD[phase].splitlines()
                    lines[number] = line.replace("yes", "no") + "reason-7"
                    self.assertIn("reason-7", self.fails(phase, "\n".join(lines)))
                    (self.pi / phase).write_text(GOOD[phase], encoding="utf-8")

    def test_a_phase_answers_only_its_own_lines(self):
        forged = "VPN-CHECK|chat|no|x|VPN-CHECK|3|yes|\nVPN-CHECK|3|yes|\n"
        (self.pi / "stop").write_text("VPN-CHECK|3|no|\nVPN-CHECK|tunnel|yes|\n")
        self.fails("chat", forged + GOOD["chat"])
        (self.pi / "stop").write_text("VPN-CHECK|tunnel|yes|\n")
        self.fails("look", GOOD["look"] + "VPN-CHECK|3|yes|\n")

    def test_a_line_that_only_holds_an_answer_is_none(self):
        restored = "VPN-CHECK|tunnel|yes|\n"
        for line in ("x VPN-CHECK|3|yes|", "VPN-CHECK|3|yes|x|y", 'VPN-CHECK|3|yes|"x'):
            with self.subTest(line=line):
                self.fails("stop", f"{line}\n{restored}")

    def test_colours_of_the_owner_do_not_matter(self):
        self.environment["ANSIBLE_FORCE_COLOR"] = "1"
        self.assertEqual(self.check()[0], 0)

    def test_silence_of_the_pi_is_no_yes(self):
        for phase in ("look", "stop", "chat"):
            with self.subTest(phase=phase):
                self.fails(phase, "")
                (self.pi / phase).write_text(GOOD[phase], encoding="utf-8")

    def test_dead_web_page_fails(self):
        for code in ("000", "502", "https 502\nhttp 301"):
            with self.subTest(code=code):
                self.fails("web", code)

    def test_page_that_answers_over_http_only_is_fine(self):
        (self.pi / "web").write_text("https 000\nhttp 200")
        self.assertEqual(self.check()[0], 0)

    def test_lost_login_fails(self):
        self.assertEqual(self.table(self.fails("ssh.down", ""))["5"], "no")
        (self.pi / "ssh.down").unlink()
        (self.pi / "calls").unlink()
        (self.pi / "chat.wait").write_text("4")
        self.assertEqual(self.table(self.fails("ssh.once", ""))["5"], "no")

    def test_too_few_watched_logins_count_as_no(self):
        shown = self.fails("logins.rare", "")
        self.assertEqual(self.table(shown), dict.fromkeys("1234", "yes") | {"5": "no"})
        self.assertIn("why: 0 of", shown)

    def test_hanging_login_fails(self):
        self.assertEqual(self.table(self.fails("ssh.hangs", ""))["5"], "no")

    def test_tunnel_that_stays_down_is_started_once_more(self):
        for lines in ("VPN-CHECK|3|yes|\nVPN-CHECK|tunnel|no|\n", ""):
            with self.subTest(lines=lines):
                (self.pi / "calls").unlink(missing_ok=True)
                (self.pi / "stop").write_text(lines, encoding="utf-8")
                self.check()
                self.assertEqual(self.calls(), ["look", "stop", "restore", "chat"])

    def test_interrupt_while_the_tunnel_is_down_starts_it_again(self):
        (self.pi / "stop.wait").write_text("20")
        status, shown = self.check(("2/3", "\x03"))
        self.assertNotEqual(status, 0, shown)
        self.assertEqual(self.calls()[-1], "restore")
        self.assertIn("OK", shown.split("^C")[-1])

    def test_second_interrupt_still_starts_the_tunnel(self):
        (self.pi / "stop.wait").write_text("20")
        (self.pi / "restore.wait").write_text("2")
        status, shown = self.check(("2/3", "\x03"), ("again", "\x03"))
        self.assertNotEqual(status, 0, shown)
        self.assertEqual(self.calls().count("restore"), 1)
        self.assertIn("OK", shown.split("^C")[-1])

    def test_interrupt_before_the_tunnel_is_touched_leaves_it_alone(self):
        (self.pi / "look.wait").write_text("20")
        status, shown = self.check(("1/3", "\x03"))
        self.assertNotEqual(status, 0, shown)
        self.assertNotIn("stop", self.calls())

    def test_nothing_happens_without_a_yes(self):
        status, _shown = self.run_script("check.sh", [(START, "no")])
        self.assertNotEqual(status, 0)
        self.assertEqual(self.calls(), [])

    def test_tunnel_not_deployed_or_switched_off(self):
        self.fails("look", "VPN-CHECK|installed|no|\n")
        self.assertEqual(self.calls(), ["look"])
        self.run_script("switch.sh", [], "off")
        self.assertNotEqual(self.run_script("check.sh", [])[0], 0)
        self.assertEqual(self.calls(), ["look"])

    def test_no_sample_file_stays_behind(self):
        self.environment["TMPDIR"] = str(self.pi)
        self.check()
        self.assertEqual(list(self.pi.glob("tmp.*")), [])


if __name__ == "__main__":
    unittest.main()
