import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import heat_report

NOW = 1_800_000_000
STEP = 300


def row(number, **changes):
    plain = {"at": NOW + number * STEP, "temp": 60.0, "free_mb": 4000, "load": 1.0, "models": [], "unloaded": []}
    return plain | changes


def heat(*values):
    return heat_report.report([row(number, temp=value) for number, value in enumerate(values)])["hot"]


class ReportTest(unittest.TestCase):
    def test_one_outlier_is_no_spell(self):
        found = heat(60, 60, 85, 60, 60)
        self.assertEqual((found["spells"], found["worst"]), (0, 85))

    def test_a_spell_lasts_until_it_is_clearly_cooler(self):
        self.assertEqual(heat(80, 80, 80, 76, 76, 76, 80, 80, 80)["spells"], 1)
        self.assertEqual(heat(80, 80, 80, 70, 70, 70, 80, 80, 80)["spells"], 2)

    def test_a_gap_ends_a_spell(self):
        rows = [row(number, temp=80) for number in (0, 1, 2, 20, 21, 22)]
        self.assertEqual(heat_report.report(rows)["hot"]["spells"], 2)

    def test_the_models_of_a_spell_are_named(self):
        rows = [
            row(0, free_mb=500, models=["small:1b"]),
            row(1, free_mb=400, models=["small:1b", "big:7b"], unloaded=["big:7b"]),
            row(2, free_mb=450, models=None),
            row(3, free_mb=450),
        ]
        found = heat_report.report(rows)
        self.assertEqual(
            found["short_of_memory"],
            {
                "known": 4,
                "spells": 1,
                "readings": 4,
                "worst": 400,
                "models": {"small:1b": 2, "big:7b": 1, "unknown": 1, "none": 1},
            },
        )
        self.assertEqual(found["hot"]["spells"], 0)
        self.assertEqual(found["unloaded"], {"big:7b": 1})

    def test_a_silent_sensor_is_unknown_and_not_cool(self):
        found = heat(None, None)
        self.assertEqual((found["known"], found["worst"]), (0, None))

    def test_old_and_damaged_lines_are_left_out(self):
        with TemporaryDirectory() as folder:
            track = Path(folder) / "track.jsonl"
            track.write_text(f"{json.dumps(row(0))}\n{{broken\n{json.dumps(row(9))}\n")
            self.assertEqual(heat_report.read(track, NOW + STEP), [row(9)])
