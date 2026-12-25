import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOP = Path("tests")
ALONE = "alone"
GIT = Path(".git")


class Loader(unittest.TestLoader):
    def __init__(self, folder):
        super().__init__()
        self.folder = folder
        self.empty = []

    def _find_test_path(self, full_path, pattern, *more):
        path = Path(full_path)
        if path.is_dir() and not path.samefile(self.folder):
            return None, False
        return super()._find_test_path(full_path, pattern, *more)

    def loadTestsFromModule(self, module, *, pattern=None):
        suite = super().loadTestsFromModule(module, pattern=pattern)
        if not hasattr(module, "__path__") and not suite.countTestCases():
            self.empty.append(f"{module.__file__} holds no test")
        return suite


def with_code(folder):
    """
    Args:
        folder: The path of a folder.

    Returns:
        The folders in it that hold programs.
    """
    return [each for each in sorted(folder.iterdir()) if each.is_dir() and any(each.rglob("*.py"))]


def is_only_folders(folder):
    """
    Args:
        folder: The path of a folder.

    Returns:
        Whether it holds folders with programs and no test file beside them.
    """
    return bool(with_code(folder)) and not any(folder.glob("test*.py")) and not any(folder.glob("*_test.py"))


def parts(folder):
    """
    Args:
        folder: The path of a folder.

    Returns:
        The folders in it that get a job of their own. One that holds only folders gives its place to them, however
        deep it lies. Below a folder with a job, only those with test files get one.
    """
    inner = with_code(folder)
    if is_only_folders(folder):
        return [part for each in inner for part in parts(each)]
    deeper = [part for each in inner if is_only_folders(each) for part in parts(each)]
    return [folder, *(part for part in deeper if any(part.rglob("test*.py")) or any(part.rglob("*_test.py")))]


def folders():
    """
    Returns:
        The parts of each folder directly below tests, and tests itself for the test files beside them.
    """
    beside = [TOP] if any(TOP.glob("test*.py")) else []
    return [each.as_posix() for each in beside + [part for each in with_code(TOP) for part in parts(each)]]


def homes_of(folder):
    """
    Args:
        folder: One of folders(), as a path.

    Returns:
        The folders with test files that run in its job, without those that another job runs.
    """
    others = {Path(each) for each in folders()} - {folder, *folder.parents}
    homes = sorted({file.parent for file in folder.rglob("test*.py")})
    return [home for home in homes if others.isdisjoint({home, *home.parents})]


def is_found(file):
    """
    Args:
        file: The path of a test file.

    Returns:
        Whether unittest looks at a file of this name.
    """
    return file.name.startswith("test") and file.stem.isidentifier()


def unreachable(folder):
    """
    Args:
        folder: One of folders(), as a path.

    Returns:
        What unittest would leave out without a word.
    """
    find = folder.glob if folder == TOP else folder.rglob
    files = sorted({*find("test*.py"), *find("*_test.py")})
    if not files:
        return [f"{folder} holds no test file"]
    parents = sorted({parent for file in files for parent in file.parents[:-1]})
    return [
        *(f"{file} needs a name like test_something.py" for file in files if not is_found(file)),
        *(f"{each} needs an __init__.py" for each in parents if not (each / "__init__.py").is_file()),
    ]


def checkout(summary):
    """
    Args:
        summary: The file that gets the numbers, which may lie in the checkout.

    Returns:
        Every other file and link of the checkout with a mark of what it holds, whatever its name is. Only what git
        keeps for itself is left out.
    """
    found = set()
    for home, below, names in os.walk("."):
        below[:] = [name for name in below if Path(home) / name != GIT]
        paths = {Path(home) / name for name in (*below, *names)} - {GIT, Path(os.path.relpath(summary))}
        found |= {(path.as_posix(), mark_of(path)) for path in paths if path.is_symlink() or path.is_file()}
    return found


def mark_of(path):
    """
    Args:
        path: a file or a link.

    Returns:
        A mark of what it holds and of who may use it.
    """
    if path.is_symlink():
        return str(path.readlink())
    return f"{path.stat().st_mode:o} {hashlib.sha256(path.read_bytes()).hexdigest()}"


def run(folder, summary):
    """
    Args:
        folder: One of folders(), as a path.
        summary: The file that gets the numbers and the skipped tests.

    Returns:
        What makes the run red, besides what the processes of its test folders say themselves.
    """
    left_out = unreachable(folder)
    if left_out:
        return left_out
    reasons, before = [], checkout(summary)
    for home in homes_of(folder):
        reasons += start_alone(home, summary)
        changed = sorted(path for path, _ in before ^ checkout(summary))
        if changed:
            return [*reasons, f"a test in {home} changes the checkout: {changed[0]}"]
    return reasons


def start_alone(home, summary):
    """
    Args:
        home: A folder that holds test files.
        summary: The file that gets the numbers and the skipped tests.

    Returns:
        What the process of this folder leaves behind when it is red. Its programs find no compiled file of another one.
    """
    words = [sys.executable, "-u", "-m", "scripts.check.run_tests", str(home), str(summary), ALONE]
    summary.touch()
    before = summary.stat().st_size
    with tempfile.TemporaryDirectory() as compiled:
        around = os.environ | {"PYTHONPYCACHEPREFIX": compiled}
        status = subprocess.run(words, stdin=subprocess.DEVNULL, env=around, check=False).returncode
    if f"### {home}: ".encode() not in summary.read_bytes()[before:]:
        return [f"a test in {home} ended the whole run"]
    return [f"{home} is red"] if status else []


def run_alone(folder, summary):
    """
    Args:
        folder: A folder that holds test files, which have this process for themselves.
        summary: The file that gets the numbers and the skipped tests.

    Returns:
        What makes the run red, besides the tests that unittest itself reports.
    """
    loader = Loader(folder)
    suite = loader.discover(str(folder), top_level_dir=".")
    found = suite.countTestCases()
    result = unittest.TextTestRunner(verbosity=2, durations=5).run(suite)
    failed = len(result.failures) + len(result.errors) + len(result.unexpectedSuccesses)
    numbers = f"{result.testsRun} tests, {len(result.skipped)} skipped, {failed} failed"
    skipped = [f"- {test}: {reason}" for test, reason in result.skipped]
    with summary.open("a", encoding="utf-8") as page:
        page.write("\n".join([f"### {folder}: {numbers}", "", *skipped, ""]))
    if result.testsRun < found and not (result.skipped or failed):
        return [*loader.empty, f"{folder}: only {result.testsRun} of {found} tests ran"]
    return loader.empty + ([] if result.wasSuccessful() else [f"{folder}: {numbers}"])


def main(arguments):
    """
    Args:
        arguments: Nothing to print the list of folders, else a folder and the summary file, and "alone" for the
            process of one test folder.

    Returns:
        The exit code.
    """
    if not arguments:
        print(f"list={json.dumps(folders())}")
        return 0
    folder, summary, *alone = arguments
    reasons = (run_alone if alone == [ALONE] else run)(Path(folder), Path(summary))
    for reason in reasons:
        print(f"::error::{reason}")
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
