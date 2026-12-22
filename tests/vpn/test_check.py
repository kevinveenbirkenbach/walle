import tempfile
import unittest
from pathlib import Path

from tests.vpn import samples, terminal
from tests.vpn.workspace import ROOT, Workspace

BIN = ROOT / "tests" / "vpn" / "bin"
START = "[yes/no]: "
GOOD = {
    "look": "VPN-CHECK|1|yes|\nVPN-CHECK|2|yes|\n",
    "stop": "VPN-CHECK|3|yes|\nVPN-CHECK|tunnel|yes|\n",
    "chat": "VPN-CHECK|chat|yes|\n",
    "restore": "VPN-CHECK|tunnel|yes|\n",
    "web": "200",
}


class CheckTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.space = Workspace(Path(folder.name))
        self.pi = self.space.root / "pi"
        self.pi.mkdir()
        for name, text in GOOD.items():
            (self.pi / name).write_text(text, encoding="utf-8")
        self.environment = {
            **self.space.environment(),
            "ANSIBLE_BIN": str(BIN / "fake_ansible.sh"),
            "FAKE_PI": str(self.pi),
        }
        self.environment["PATH"] = f"{BIN}:{self.environment['PATH']}"
        self.run_script("setup.sh", [(START, "no"), (START, "no")], self.file())

    def file(self):
        path = self.space.root / "tunnel.conf"
        path.write_text(samples.proton(samples.key(), samples.key()), encoding="utf-8")
        path.chmod(0o600)
        return str(path)

    def run_script(self, script, answers, *args):
        command = ["bash", f"scripts/vpn/{script}", *args]
        return terminal.run(command, self.environment, self.space.root, answers)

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

    def test_five_times_yes(self):
        status, shown = self.check()
        self.assertEqual(status, 0, shown)
        self.assertEqual(self.calls(), ["look", "stop", "chat"])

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

    def test_silence_of_the_pi_is_no_yes(self):
        for phase in ("look", "stop", "chat"):
            with self.subTest(phase=phase):
                self.fails(phase, "")
                (self.pi / phase).write_text(GOOD[phase], encoding="utf-8")

    def test_dead_web_page_fails(self):
        self.fails("web", "000")
        self.fails("web", "502")

    def test_lost_login_fails(self):
        self.fails("ssh.down", "")

    def test_tunnel_that_stays_down_is_started_once_more(self):
        lines = "VPN-CHECK|3|yes|\nVPN-CHECK|tunnel|no|\n"
        (self.pi / "stop").write_text(lines, encoding="utf-8")
        self.check()
        self.assertEqual(self.calls(), ["look", "stop", "restore", "chat"])

    def test_interrupt_while_the_tunnel_is_down_starts_it_again(self):
        (self.pi / "stop.wait").touch()
        status, shown = self.check(("2/3", "\x03"))
        self.assertNotEqual(status, 0, shown)
        self.assertEqual(self.calls()[-1], "restore")

    def test_interrupt_before_the_tunnel_is_touched_leaves_it_alone(self):
        (self.pi / "look.wait").touch()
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
