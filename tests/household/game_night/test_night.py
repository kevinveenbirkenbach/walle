from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROGRAM = Path(__file__).resolve().parents[3] / "inner/skills/home/walle-game-score/night.py"


class GameNightTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.file = self.folder / "nights.json"

    def run_night(self, command, player="", *rest):
        return subprocess.run([sys.executable, str(PROGRAM), "--file", str(self.file), command, *rest], input=f"{player}\n", capture_output=True, text=True, check=False)

    def do(self, *words):
        done = self.run_night(*words)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def refuse(self, *words):
        before = self.file.read_bytes() if self.file.exists() else None
        done = self.run_night(*words)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertEqual(done.stdout, "")
        self.assertEqual(self.file.read_bytes() if self.file.exists() else None, before)
        return done.stderr

    def begin(self, *players):
        self.do("start")
        for player in players:
            self.do("add", player)

    def order(self):
        return [line.split(" ")[1] for line in self.do("table").splitlines()]

    def test_a_wrong_entry_is_taken_back(self):
        self.begin("Ada", "Bo")
        self.do("points", "Ada", "5")
        before = self.do("table")
        self.do("win", "Bo")
        self.assertEqual(self.order(), ["Bo", "Ada"])
        self.do("undo")
        self.assertEqual(self.do("table"), before)

    def test_undo_goes_back_one_entry_at_a_time_and_stops_at_the_start(self):
        self.begin("Ada")
        empty = self.do("table")
        self.do("points", "Ada", "5")
        one = self.do("table")
        self.do("points", "Ada", "-2")
        self.do("undo")
        self.assertEqual(self.do("table"), one)
        self.do("undo")
        self.assertEqual(self.do("table"), empty)
        self.assertIn("Ada", self.do("undo"))
        self.refuse("table")
        self.refuse("undo")

    def test_a_wrong_name_is_taken_back_and_the_score_stays(self):
        self.begin("Ada")
        self.do("win", "Ada")
        before = self.do("table")
        self.do("add", "Boo")
        self.assertIn("Boo", self.do("undo"))
        self.assertEqual(self.do("table"), before)
        self.do("add", "Bo")
        self.assertEqual(self.order(), ["Ada", "Bo"])

    def test_a_mistake_seen_after_the_end_can_be_corrected(self):
        self.begin("Ada", "Bo")
        self.do("win", "Bo")
        self.do("end")
        self.do("undo")
        self.do("undo")
        self.do("win", "Ada")
        self.assertIn("Ada", self.do("end"))

    def test_wins_come_before_points_and_points_decide_a_tie(self):
        self.begin("Ada", "Bo", "Cy")
        self.do("points", "Ada", "100")
        self.do("win", "Bo")
        self.do("win", "Cy")
        self.do("points", "Cy", "1")
        self.assertEqual(self.order(), ["Cy", "Bo", "Ada"])

    def test_equal_players_share_a_place_and_the_win(self):
        self.begin("Ada", "Bo", "Cy")
        self.do("win", "Ada")
        self.do("win", "Bo")
        places = [line.split(".")[0] for line in self.do("table").splitlines()]
        self.assertEqual(places, ["1", "1", "3"])
        last = self.do("end")
        self.assertIn("Ada", last)
        self.assertIn("Bo", last)
        self.assertNotIn("Cy", last)

    def test_the_end_names_the_winner_and_the_next_night_starts_empty(self):
        self.begin("Ada", "Bo")
        self.do("win", "Bo")
        last = self.do("end")
        self.assertIn("Bo", last)
        self.assertNotIn("Ada", last)
        self.assertEqual(self.order(), ["Bo", "Ada"])
        self.refuse("win", "Bo")
        self.do("start")
        self.refuse("win", "Bo")
        self.assertNotIn("Bo", self.file.read_text(encoding="utf-8"))

    def test_a_night_without_entries_has_no_winner(self):
        self.begin("Ada")
        self.assertNotIn("Ada", self.do("end"))

    def test_a_player_who_asks_is_gone_with_every_entry(self):
        self.begin("Ada", "Bo")
        self.do("win", "Ada")
        self.do("points", "Bo", "1")
        self.do("forget", "ADA")
        self.assertNotIn("ada", self.file.read_text(encoding="utf-8").casefold())
        self.assertEqual(self.order(), ["Bo"])
        self.assertEqual([path.name for path in self.folder.iterdir()], [self.file.name])
        self.refuse("forget", "Ada")

    def test_a_player_can_be_deleted_after_the_night(self):
        self.begin("Ada")
        self.do("win", "Ada")
        self.do("end")
        self.do("forget", "Ada")
        self.assertNotIn("Ada", self.file.read_text(encoding="utf-8"))
        self.do("start")

    def test_a_draft_left_by_a_power_cut_goes_with_the_next_entry(self):
        self.begin("Ada", "Bo")
        draft = self.folder / f".{self.file.name}.draft"
        draft.write_text("Ada", encoding="utf-8")
        self.do("forget", "Ada")
        self.assertFalse(draft.exists())

    def test_a_write_that_fails_keeps_the_last_table(self):
        self.begin("Ada")
        before = self.do("table")
        blocked = self.folder / f".{self.file.name}.draft"
        blocked.mkdir()
        self.refuse("win", "Ada")
        self.assertEqual(self.do("table"), before)

    def test_a_nickname_is_taken_once_and_found_in_any_case(self):
        self.begin("Ada")
        self.refuse("add", "ADA")
        self.do("win", "aDA")
        self.assertIn("Ada", self.do("table"))

    def test_a_name_that_could_be_a_command_or_a_second_line_is_refused(self):
        self.begin()
        for name in ("$(id)", "a;b", "a\nb", "a`b`", '"a"', "", " ", ".a", "a.", "a  b", "a_b", "a" * 21, "\u0301a"):
            with self.subTest(name=name):
                self.assertNotEqual(self.run_night("add", name).returncode, 0)
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8"))["night"]["players"], [])

    def test_names_of_every_language_play(self):
        self.begin("Zo\u00eb", "Łukasz", "Дана", "हिना", "Bo 2")
        self.refuse("add", "Zoe\u0308")
        self.do("win", "zoe\u0308")
        self.assertEqual(self.order()[0], "Zo\u00eb")

    def test_the_card_fits_the_screen_and_counts_who_is_left_out(self):
        players = [f"Player number {number:02}" for number in range(12)]
        self.begin(*players)
        self.do("points", players[7], "1000000")
        card = self.do("card").rstrip("\n")
        self.assertLessEqual(len(card), 120)
        self.assertTrue(card.isprintable())
        self.assertTrue(card.startswith(f"1. {players[7]}"))
        shown = sum(player in card for player in players)
        self.assertIn(f"+{len(players) - shown} ", card)

    def test_one_long_line_still_fits(self):
        self.begin("a" * 20)
        for _ in range(3):
            self.do("points", "a" * 20, "-1000000")
        self.do("win", "a" * 20)
        self.assertLessEqual(len(self.do("card").rstrip("\n")), 120)

    def test_points_without_a_meaning_are_refused(self):
        self.begin("Ada")
        for amount in ("0", "1000001", "-1000001"):
            with self.subTest(amount=amount):
                self.refuse("points", "Ada", amount)
        self.assertEqual(self.run_night("points", "Ada", "many").returncode, 2)

    def test_commands_need_a_night(self):
        self.assertIn(str(self.file), self.refuse("table"))
        self.begin("Ada")
        self.refuse("start")
        self.do("end")
        for words in (("end",), ("add", "Ada"), ("win", "Ada")):
            with self.subTest(words=words):
                self.refuse(*words)

    def test_a_missing_folder_and_a_broken_file_are_named(self):
        self.file.write_text("not json", encoding="utf-8")
        self.assertIn(str(self.file), self.refuse("start"))
        self.file.write_text("[]", encoding="utf-8")
        self.assertIn(str(self.file), self.refuse("start"))
        self.file = self.folder / "absent" / "nights.json"
        self.assertIn(str(self.file.parent), self.refuse("start"))

    def test_the_file_belongs_to_its_owner_only(self):
        self.begin("Ada")
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)

    def test_entries_of_two_people_at_the_same_time_both_count(self):
        self.begin("Ada")
        command = [sys.executable, str(PROGRAM), "--file", str(self.file), "win"]
        running = [subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL) for _ in range(8)]
        for one in running:
            one.communicate(b"Ada\n")
        self.assertEqual([one.returncode for one in running], [0] * 8)
        self.assertIn("8", self.do("table"))


if __name__ == "__main__":
    unittest.main()
