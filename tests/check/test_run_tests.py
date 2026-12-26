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

    def test_a_folder_of_folders_gives_its_place_to_them_until_it_holds_a_test_itself(self):
        house = {"tests/house/__init__.py": "", "tests/house/bell/test_a.py": GOOD, "tests/house/door/__init__.py": ""}
        self.write(house | {"tests/house/notes/plan.md": ""})
        self.assertEqual(self.call().stdout, 'list=["tests/house/bell", "tests/house/door", "tests/pi"]\n')
        self.write({"tests/house/boot_test.py": GOOD})
        self.assertEqual(self.call().stdout, 'list=["tests/house", "tests/pi"]\n')

    def test_a_folder_of_folders_deep_inside_gets_jobs_of_its_own_and_runs_once(self):
        deep = {"tests/pi/grow/__init__.py": "", "tests/pi/grow/desk/__init__.py": "", "tests/pi/grow/desk/test_a.py": BAD}
        self.write(deep | {"tests/pi/grow/help/__init__.py": ""})
        self.write({"tests/pi/host/__init__.py": "", "tests/pi/host/test_b.py": GOOD})
        self.assertEqual(self.call().stdout, 'list=["tests/pi", "tests/pi/grow/desk"]\n')
        self.green({}, "tests/pi", "tests/pi/host: 1 tests")
        self.red({}, "tests/pi/grow/desk", "tests/pi/grow/desk: 1 tests, 0 skipped, 1 failed")

    def test_a_good_folder_is_green(self):
        self.green({}, "tests/pi", "### tests/pi: 1 tests, 0 skipped, 0 failed")

    def test_the_files_beside_the_folders_run_without_the_folders(self):
        self.green({"tests/test_beside.py": GOOD, "tests/pi/test_bad.py": BAD}, "tests", "### tests: 1 tests")

    def test_a_nested_folder_runs(self):
        self.green({"tests/pi/deep/__init__.py": "", "tests/pi/deep/test_b.py": GOOD}, "tests/pi", "tests/pi/deep: 1 tests")

    def test_a_folder_cannot_switch_off_the_tests_of_another_one(self):
        for off in ("unittest.TestCase.run = lambda self, result=None: result", "import os; os._exit(0)"):
            with self.subTest(off):
                files = {"tests/pi/deep/__init__.py": f"import unittest\n{off}\n", "tests/pi/deep/test_b.py": GOOD}
                self.red(files | {"tests/pi/test_bad.py": BAD}, "tests/pi", "tests/pi: 2 tests, 0 skipped, 1 failed")

    def test_a_folder_cannot_rewrite_the_tests_of_another_one(self):
        rewrite = f"from pathlib import Path\nPath('tests/pi/zoo/test_bad.py').write_text({GOOD!r})\n"
        files = {"tests/pi/deep/__init__.py": "", "tests/pi/deep/test_b.py": f"{rewrite}{GOOD}"}
        files |= {"tests/pi/zoo/__init__.py": "", "tests/pi/zoo/test_bad.py": BAD}
        self.red(files, "tests/pi", "a test in tests/pi/deep changes the checkout: tests/pi/zoo/test_bad.py")

    def test_a_folder_cannot_leave_a_compiled_file_that_hides_the_tests_of_another_one(self):
        hide = (
            "import importlib.util, os, py_compile\nfrom pathlib import Path\n"
            "bad = Path('tests/pi/zoo/test_bad.py')\ntrue = bad.read_text(), bad.stat()\n"
            f"bad.write_text({GOOD!r}.ljust(len(true[0])))\nos.utime(bad, ns=(true[1].st_atime_ns, true[1].st_mtime_ns))\n"
            "py_compile.compile(str(bad))\nbad.write_text(true[0])\nos.utime(bad, ns=(true[1].st_atime_ns, true[1].st_mtime_ns))\n"
        )
        files = {"tests/pi/deep/__init__.py": "", "tests/pi/deep/test_b.py": f"{hide}{GOOD}"}
        files |= {"tests/pi/zoo/__init__.py": "", "tests/pi/zoo/test_bad.py": f"{BAD}{'#' * 40}\n"}
        self.red(files, "tests/pi", "tests/pi/zoo is red")

    def test_no_name_hides_a_change_of_the_checkout(self):
        for name in (".hidden", "__pycache__/x.pyc", ".cache/deep/x", "node_modules/x.js"):
            with self.subTest(name):
                write = f"from pathlib import Path\np = Path({name!r})\np.parent.mkdir(parents=True, exist_ok=True)\np.write_text('x')\n"
                files = {"tests/pi/deep/__init__.py": "", "tests/pi/deep/test_b.py": f"{write}{GOOD}"}
                self.red(files, "tests/pi", f"a test in tests/pi/deep changes the checkout: {name}")
                (self.room / name).unlink()

    def test_a_test_cannot_take_the_rights_of_a_file_away(self):
        (self.room / "tests/pi/test_good.py").chmod(0o644)
        files = {"tests/pi/deep/__init__.py": "", "tests/pi/deep/test_b.py": f"import os\nos.chmod('tests/pi/test_good.py', 0o600)\n{GOOD}"}
        self.red(files, "tests/pi", "a test in tests/pi/deep changes the checkout: tests/pi/test_good.py")

    def test_a_link_to_a_folder_is_a_change_of_the_checkout(self):
        files = {"tests/pi/deep/__init__.py": "", "tests/pi/deep/test_b.py": f"import os\nos.symlink('/tmp', 'json')\n{GOOD}"}
        self.red(files, "tests/pi", "a test in tests/pi/deep changes the checkout: json")

    def test_a_folder_cannot_speak_for_another_one(self):
        lie = "open('summary.md', 'a').write('### tests/pi/zoo: 9 tests')\n"
        files = {"tests/pi/deep/__init__.py": "", "tests/pi/deep/test_b.py": f"{lie}{GOOD}"}
        files |= {"tests/pi/zoo/__init__.py": "", "tests/pi/zoo/test_quiet.py": f"import os\nos._exit(0)\n{GOOD}"}
        self.red(files, "tests/pi", "a test in tests/pi/zoo ended the whole run")

    def test_tests_that_do_nothing_are_red(self):
        off = "unittest.TestCase.run = lambda self, result=None: result\n"
        self.red({"tests/pi/test_bad.py": f"{BAD}{off}"}, "tests/pi", "tests/pi: only 0 of 2 tests ran")

    def test_a_folder_that_ends_without_a_word_is_red(self):
        self.red({"tests/pi/test_quiet.py": f"{GOOD}import os\nos._exit(0)\n"}, "tests/pi", "a test in tests/pi ended the whole run")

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
