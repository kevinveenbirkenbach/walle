import contextlib
import io
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import unload_gate

GOOD = [sys.executable, "-c", "print('private')"]
BAD = [sys.executable, "-c", "raise SystemExit(3)"]


class GateTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "failures"

    def run_gate(self, route):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = unload_gate.main(route, self.path)
        self.assertEqual(out.getvalue(), "")
        return status, err.getvalue()

    def test_a_good_look_says_nothing(self):
        self.assertEqual(self.run_gate(GOOD), (0, ""))

    def test_the_third_failure_in_a_row_is_told_once(self):
        told = [self.run_gate(BAD)[0] for _ in range(5)]
        self.assertEqual(told, [0, 0, 1, 0, 0])

    def test_a_good_look_ends_the_row(self):
        told = [self.run_gate(route)[0] for route in (BAD, BAD, GOOD, BAD, BAD)]
        self.assertEqual(told, [0, 0, 0, 0, 0])

    def test_a_route_that_does_not_exist_counts_as_a_failure(self):
        self.run_gate(["/does/not/exist"])
        self.assertEqual(unload_gate.counted(self.path), 1)

    def test_without_a_route_it_names_the_usage(self):
        with self.assertRaisesRegex(SystemExit, "Usage"):
            unload_gate.main([], self.path)
