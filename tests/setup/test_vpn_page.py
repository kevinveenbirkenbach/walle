import os
import re
import shutil
import subprocess
import unittest

from tests.household.vpn import _samples as samples
from tests.household.vpn import _terminal as terminal
from tests.household.vpn._workspace import BLOCKED, ROOT, WorkspaceTest
from tests.household.vpn.test_check import GOOD

ASKED = "[yes/no]: "
MOST_STEPS = 8
STUB = ROOT / "tests/pi/_box_stub.py"
OPEN = re.compile(r"(\\ )?\\\.\\\.\\\.|<[^<>]*>")


def steps():
    """
    Returns:
        The text of each numbered step of the page, by its number.
    """
    page = (ROOT / "docs/household/vpn.md").read_text(encoding="utf-8")
    guide = page.split("\n## Step by step\n")[1].split("\n## ")[0]
    parts = re.split(r"^### (\d+)\. .*$", guide, flags=re.MULTILINE)
    return dict(zip(map(int, parts[1::2]), parts[2::2], strict=True))


def quoted(step):
    """
    Args:
        step: the text of one step.

    Returns:
        What it says that the screen shows.
    """
    return re.findall(r"`((?:Step|OK:|FAIL:) [^`]*)`", step)


class PageTest(WorkspaceTest):
    def setUp(self):
        super().setUp()
        for name, text in GOOD.items():
            (self.space.pi / name).write_text(text, encoding="utf-8")
        self.file = self.space.root / "tunnel.conf"
        self.file.write_text(samples.proton(samples.key(), samples.key()), encoding="utf-8")

    def shows(self, script, answers, *words):
        command = ["bash", f"scripts/household/vpn/{script}", *words]
        shown = terminal.run(command, self.space.environment(), self.space.root, answers, 60)[1]
        return shown.replace("\r\n", "\n")

    def set_up(self):
        return self.shows("setup.sh", [(ASKED, "no"), (ASKED, "yes")], str(self.file))

    def deployed(self):
        """
        Returns:
            What a deploy of the Pi shows that went well.
        """
        programs = self.space.root / "programs"
        programs.mkdir()
        (programs / "ssh").symlink_to(shutil.which("echo"))
        for name in ("infinito", "python"):
            (programs / name).symlink_to(STUB)
        environment = self.space.environment() | {
            "INFINITO_BIN": str(programs / "infinito"),
            "MIN_FREE_GB": "0",
            "PATH": f"{programs}:{os.environ['PATH']}",
            "PI_HOST": "walle",
            "PYTHON_BIN": str(programs / "python"),
            "STUB_LOG": str(self.space.root / "calls.log"),
            "STUB_RECAP": "walle : ok=1 changed=0 unreachable=0 failed=0",
        }
        done = subprocess.run(
            ["bash", "scripts/deploy/pi.sh"], cwd=self.space.root, env=environment, capture_output=True, text=True, check=False
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def assert_shown(self, wanted, shown):
        self.assertTrue(wanted)
        for line in wanted:
            with self.subTest(line=line):
                self.assertRegex(shown, OPEN.sub(".*", re.escape(line)))

    def test_every_answer_to_the_question_whether_all_is_ready_is_the_real_one(self):
        shown = self.shows("setup.sh", [])
        template = self.space.rules.read_text(encoding="utf-8")
        self.space.rules.write_text(BLOCKED, encoding="utf-8")
        shown += self.shows("setup.sh", [])
        self.space.rules.write_text(template, encoding="utf-8")
        (self.space.pi / "rules").write_text("", encoding="utf-8")
        shown += self.shows("setup.sh", [])
        self.assert_shown(quoted(steps()[2]), shown)

    def test_a_deploy_ends_as_the_page_says(self):
        *_, last = self.deployed().splitlines()
        for number in (1, 6):
            self.assert_shown(quoted(steps()[number]), last)

    def test_the_steps_of_the_setup_are_the_ones_on_the_screen(self):
        shown = self.set_up()
        self.assert_shown(quoted(steps()[5]), shown)
        named = re.findall(r"Step \d of \d: [^`=\n]*[^`= \n]", steps()[5])
        self.assertEqual(named, re.findall(r"Step \d of \d: [^=\n]*[^= \n]", shown))

    def test_the_table_of_the_check_is_the_one_on_the_screen(self):
        self.set_up()
        shown = self.shows("check.sh", [(ASKED, "yes")])
        [table] = re.findall(r"```text\n(.*?)```", steps()[7], re.DOTALL)
        self.assertIn(table, shown)
        self.assertIn("Start now?", shown)

    def test_the_last_of_at_most_eight_steps_is_the_way_back_and_answers_as_the_page_says(self):
        self.set_up()
        *_, last = steps()
        self.assertLessEqual(last, MOST_STEPS)
        self.assert_shown(quoted(steps()[last]), self.shows("switch.sh", [], "off") + self.deployed())


if __name__ == "__main__":
    unittest.main()
