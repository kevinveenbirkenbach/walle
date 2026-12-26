from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.household.screen import _bench as bench

SCRIPT = bench.REPO / "scripts/pi/remote/household/desktop.sh"
DESKTOP, FACE = "pi/display-manager.service", "box/walle-screen.service"


class Desktop(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.stand = Path(scratch.name)
        for name in ("pi", "box", "bin"):
            (self.stand / name).mkdir()
        for name in ("systemctl", "incus"):
            (self.stand / "bin" / name).symlink_to(Path(__file__).with_name("fake_pi.sh"))
        self.put("loaded", "loaded")
        self.put("default", "graphical.target")
        self.put("fails", "")
        self.put(DESKTOP, "")

    def put(self, name: str, text: str) -> None:
        (self.stand / name).write_text(f"{text}\n", encoding="utf-8")

    def wish(self, word: str) -> tuple[int, list[str], str]:
        """Args:
            word: on or off.

        Returns:
            Exit status, who has the projector now, and what the next start of the Pi brings.
        """
        environment = os.environ | {"STAND": str(self.stand), "PATH": f"{self.stand / 'bin'}:{os.environ['PATH']}"}
        done = subprocess.run(["bash", str(SCRIPT), "walle", "home", word], env=environment, capture_output=True, check=False)
        holders = [name for name in (DESKTOP, FACE) if (self.stand / name).exists()]
        return done.returncode, holders, (self.stand / "default").read_text(encoding="utf-8").strip()

    def test_walle_gets_the_projector_for_good_and_the_desktop_only_until_the_next_start(self) -> None:
        self.assertEqual(self.wish("off"), (0, [FACE], "multi-user.target"))
        self.assertEqual(self.wish("off"), (0, [FACE], "multi-user.target"))
        self.assertEqual(self.wish("on"), (0, [DESKTOP], "multi-user.target"))
        self.assertEqual(self.wish("off"), (0, [FACE], "multi-user.target"))

    def test_a_desktop_that_does_not_start_leaves_the_projector_to_walle(self) -> None:
        self.wish("off")
        self.put("fails", "pi start display-manager.service")
        self.assertEqual(self.wish("on"), (1, [FACE], "multi-user.target"))

    def test_the_desktop_waits_until_walle_has_let_go(self) -> None:
        self.wish("off")
        self.put("fails", "box stop walle-screen.service")
        self.assertEqual(self.wish("on"), (1, [FACE], "multi-user.target"))

    def test_the_desktop_comes_also_when_the_box_is_down(self) -> None:
        self.wish("off")
        (self.stand / FACE).unlink()
        self.put("fails", "box stop walle-screen.service")
        self.assertEqual(self.wish("on"), (0, [DESKTOP], "multi-user.target"))

    def test_walle_waits_until_the_desktop_has_let_go(self) -> None:
        self.put("fails", "pi stop display-manager.service")
        self.assertEqual(self.wish("off"), (1, [DESKTOP], "graphical.target"))

    def test_a_pi_without_a_desktop_and_a_wrong_word_change_nothing(self) -> None:
        self.assertEqual(self.wish("maybe"), (1, [DESKTOP], "graphical.target"))
        (self.stand / DESKTOP).unlink()
        self.put(FACE, "")
        self.put("loaded", "not-found")
        for word in ("on", "off"):
            with self.subTest(word):
                self.assertEqual(self.wish(word), (1, [FACE], "graphical.target"))


if __name__ == "__main__":
    unittest.main()
