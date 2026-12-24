import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

CASE = "import unittest\nclass A(unittest.TestCase):\n    "
GOOD = CASE + "def test_a(self):\n        pass\n"
BAD = CASE + "def test_a(self):\n        self.fail()\n"
ENDS = CASE + "@classmethod\n    def setUpClass(cls):\n        raise SystemExit(0)\n    def test_a(self):\n        pass\n"
SKIPPED = "import unittest\nraise unittest.SkipTest('needs node')\n"
FUNCTION = "def test_a():\n    assert False\n"
MIXIN = "class Shared:\n    def test_a(self):\n        pass\n"


class RunTests(unittest.TestCase):
    def setUp(self):
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.write({"tests/__init__.py": "", "tests/pi/__init__.py": "", "tests/pi/test_good.py": GOOD})

    def write(self, files):
        for name, text in files.items():
            path = self.room / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def call(self, *arguments):
        return subprocess.run(
            [sys.executable, "-m", "scripts.check.run_tests", *arguments],
            cwd=self.room,
            env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )

    def red(self, files, folder, reason):
        self.write(files)
        done = self.call(folder, "summary.md")
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(f"::error::{reason}", done.stdout)

    def green(self, files, folder, summary):
        self.write(files)
        done = self.call(folder, "summary.md")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(summary, (self.room / "summary.md").read_text(encoding="utf-8"))

    def test_the_list_names_folders_with_code_and_tests_only_with_files_of_its_own(self):
        self.write({"tests/notes/plan.md": "", "tests/shapes/__init__.py": ""})
        self.assertEqual(self.call().stdout, 'list=["tests/pi", "tests/shapes"]\n')
        self.write({"tests/test_beside.py": GOOD})
        self.assertEqual(self.call().stdout, 'list=["tests", "tests/pi", "tests/shapes"]\n')

    def test_a_good_folder_is_green(self):
        self.green({}, "tests/pi", "### tests/pi: 1 tests, 0 skipped, 0 failed")

    def test_the_files_beside_the_folders_run_without_the_folders(self):
        self.green({"tests/test_beside.py": GOOD, "tests/pi/test_bad.py": BAD}, "tests", "### tests: 1 tests")

    def test_a_nested_folder_runs(self):
        self.green({"tests/pi/deep/__init__.py": "", "tests/pi/deep/test_b.py": GOOD}, "tests/pi", ": 2 tests")

    def test_a_skipped_file_is_green_and_named_with_its_reason(self):
        self.green({"tests/pi/test_node.py": SKIPPED}, "tests/pi", "1 skipped, 0 failed\n\n- tests.pi.test_node")
        self.green({"tests/test_beside.py": SKIPPED}, "tests", ": needs node")

    def test_a_failed_test_is_red(self):
        self.red({"tests/pi/test_bad.py": BAD}, "tests/pi", "tests/pi: 2 tests, 0 skipped, 1 failed")

    def test_a_file_that_cannot_be_read_is_red(self):
        self.red({"tests/pi/test_bad.py": "import no_such_module"}, "tests/pi", "tests/pi: 2 tests")

    def test_a_test_that_ends_the_run_is_red(self):
        self.red({"tests/pi/test_ends.py": ENDS}, "tests/pi", "a test in tests/pi ended the whole run")

    def test_a_file_without_a_test_that_unittest_finds_is_red(self):
        self.red({"tests/pi/test_function.py": FUNCTION}, "tests/pi", f"{self.room}/tests/pi/test_function.py holds")
        self.red({"tests/test_mixin.py": MIXIN}, "tests", f"{self.room}/tests/test_mixin.py holds no test")

    def test_a_folder_without_test_files_is_red(self):
        self.red({"tests/shapes/__init__.py": ""}, "tests/shapes", "tests/shapes holds no test file")

    def test_a_name_that_unittest_passes_over_is_red(self):
        self.red({"tests/pi/boot_test.py": GOOD}, "tests/pi", "tests/pi/boot_test.py needs a name")
        self.red({"tests/pi/test-boot.py": GOOD}, "tests/pi", "tests/pi/test-boot.py needs a name")

    def test_a_folder_that_unittest_passes_over_is_red(self):
        self.red({"tests/pi/deep/test_b.py": GOOD}, "tests/pi", "tests/pi/deep needs an __init__.py")


if __name__ == "__main__":
    unittest.main()
