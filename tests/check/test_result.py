import os
import re
import subprocess
import unittest
from pathlib import Path

import yaml

SCRIPT = Path(__file__).parent / "result.sh"
ROOT = Path(__file__).resolve().parents[2]
EXPRESSION = re.compile(r"\$\{\{ (.+?) \}\}")


def status(results, journey):
    environment = os.environ | {"RESULTS": results, "JOURNEY": journey}
    return subprocess.run(["bash", str(SCRIPT)], env=environment, capture_output=True, check=False).returncode


def refusal_of_the_workflow(values):
    """Args:
        values: what GitHub knows at the end of a run, by the name an expression uses.

    Returns:
        The exit status of the step of the result job that judges the run, with its environment filled in from them.
    """
    workflow = yaml.load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    step = workflow["jobs"]["result"]["steps"][-1]
    given = {name: EXPRESSION.sub(lambda found: values[found[1]], value) for name, value in step["env"].items()}
    return subprocess.run(["bash", "-c", step["run"]], cwd=ROOT, env=os.environ | given, capture_output=True, check=False).returncode


class Result(unittest.TestCase):
    def test_a_run_whose_parts_all_ended_well_is_green(self):
        for results, journey in (("success success success", "true"), ("success success skipped", "false")):
            with self.subTest(results=results):
                self.assertEqual(status(results, journey), 0)

    def test_a_run_with_a_part_that_did_not_end_well_is_red(self):
        for results in ("failure success success", "success failure skipped", "success success failure", "success cancelled success", "success success cancelled", "success skipped success", "skipped success success", "success success", ""):
            with self.subTest(results=results):
                self.assertNotEqual(status(results, "false"), 0)

    def test_a_long_test_that_was_needed_and_left_out_is_red(self):
        for journey in ("true", ""):
            with self.subTest(journey=journey):
                self.assertNotEqual(status("success success skipped", journey), 0)

    def test_the_workflow_tells_the_judge_how_the_run_ended(self):
        ended = {"needs.folders.result": "success", "needs.tests.result": "success", "needs.journey.result": "skipped"}
        self.assertEqual(refusal_of_the_workflow(ended | {"needs.folders.outputs.journey": "false"}), 0)
        self.assertNotEqual(refusal_of_the_workflow(ended | {"needs.folders.outputs.journey": "true"}), 0)
        cancelled = ended | {"needs.tests.result": "cancelled", "needs.folders.outputs.journey": "false"}
        self.assertNotEqual(refusal_of_the_workflow(cancelled), 0)
