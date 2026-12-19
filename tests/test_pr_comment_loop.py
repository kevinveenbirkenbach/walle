import pathlib
import unittest
from importlib import util

SCRIPT = pathlib.Path(__file__).parents[1] / "inner/skills/pr-comment-loop/scripts/monitor.py"
spec = util.spec_from_file_location("monitor", SCRIPT)
monitor = util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(monitor)


class TestPrCommentMonitor(unittest.TestCase):
    def test_external_count_ignores_walle(self) -> None:
        items = [{"user": {"login": "wallededomo"}}, {"user": {"login": "reviewer"}}]
        self.assertEqual(1, monitor.external_count(items, "wallededomo"))

    def test_checks_are_pending_until_every_run_is_complete(self) -> None:
        self.assertEqual("pending", monitor.checks_state([{"status": "queued", "conclusion": None}]))

    def test_checks_are_success_when_completed_runs_are_green_or_neutral(self) -> None:
        runs = [
            {"status": "completed", "conclusion": "success"},
            {"status": "completed", "conclusion": "skipped"},
        ]
        self.assertEqual("success", monitor.checks_state(runs))

    def test_any_failed_check_wins(self) -> None:
        runs = [
            {"status": "completed", "conclusion": "success"},
            {"status": "completed", "conclusion": "failure"},
        ]
        self.assertEqual("failure", monitor.checks_state(runs))


if __name__ == "__main__":
    unittest.main()
