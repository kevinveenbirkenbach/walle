import os
import subprocess
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parent / "result.sh"


def status(results):
    environment = os.environ | {"RESULTS": results}
    return subprocess.run(["bash", str(SCRIPT)], env=environment, capture_output=True, check=False).returncode


class Result(unittest.TestCase):
    def test_a_run_whose_parts_all_ended_well_is_green(self):
        for journey in ("success", "skipped"):
            with self.subTest(journey):
                self.assertEqual(status(f"success success {journey}"), 0)

    def test_a_run_with_a_part_that_did_not_end_well_is_red(self):
        for results in ("failure success success", "success failure skipped", "success success failure", "success cancelled success", "success skipped success", "skipped success success", "success success", ""):
            with self.subTest(results=results):
                self.assertNotEqual(status(results), 0)
