from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.household.screen import _bench as bench

NODE = shutil.which("node")
SCENES = Path(__file__).with_name("page.js")
PHOTOS = bench.REPO / "inner" / "screen" / "photos.js"


@unittest.skipUnless(NODE, "node is not installed, so the page's script cannot run here")
class PhotoShow(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        done = subprocess.run([NODE, str(SCENES), str(PHOTOS)], capture_output=True, text=True, timeout=60, check=True)
        cls.seen = json.loads(done.stdout)

    def test_running_show_puts_one_picture_and_its_date_in_front(self) -> None:
        shown = self.seen["shown"]
        self.assertEqual((shown["fronts"], shown["empty"]), (1, False))
        self.assertTrue(shown["date"])

    def test_show_that_was_stopped_while_a_picture_was_drawn_stays_empty(self) -> None:
        self.assertEqual(self.seen["stoppedWhileDrawing"], {"fronts": 0, "held": 0, "date": "", "empty": False})

    def test_show_reopened_on_an_empty_folder_holds_no_old_picture(self) -> None:
        self.assertEqual(self.seen["reopenedOnAnEmptyFolder"], {"fronts": 0, "held": 0, "date": "", "empty": True})

    def test_folder_emptied_while_the_show_runs_clears_the_picture(self) -> None:
        self.assertEqual(self.seen["emptiedWhileRunning"], {"fronts": 0, "held": 0, "date": "", "empty": True})

    def test_show_the_page_server_closed_holds_no_picture(self) -> None:
        closed = self.seen["closedByTheServer"]
        self.assertEqual((closed["fronts"], closed["held"], closed["date"]), (0, 0, ""))
