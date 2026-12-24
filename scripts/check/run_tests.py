import json
import sys
import unittest
from pathlib import Path

TOP = Path("tests")


class Loader(unittest.TestLoader):
    def __init__(self, folder):
        super().__init__()
        self.folder = folder
        self.empty = []

    def _match_path(self, path, full_path, pattern):
        wanted = self.folder != TOP or Path(full_path).parent.samefile(TOP)
        return wanted and super()._match_path(path, full_path, pattern)

    def loadTestsFromModule(self, module, *, pattern=None):
        suite = super().loadTestsFromModule(module, pattern=pattern)
        if not hasattr(module, "__path__") and not suite.countTestCases():
            self.empty.append(f"{module.__file__} holds no test")
        return suite


def folders():
    """
    Returns:
        The folders directly below tests, and tests itself for the test files beside them.
    """
    below = [each for each in sorted(TOP.iterdir()) if each.is_dir() and any(each.rglob("*.py"))]
    return [each.as_posix() for each in ([TOP] if any(TOP.glob("test*.py")) else []) + below]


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


def run(folder, summary):
    """
    Args:
        folder: One of folders(), as a path.
        summary: The file that gets the numbers and the skipped tests.

    Returns:
        What makes the run red, besides the tests that unittest itself reports.
    """
    left_out = unreachable(folder)
    if left_out:
        return left_out
    loader = Loader(folder)
    suite = loader.discover(str(folder), top_level_dir=".")
    try:
        result = unittest.TextTestRunner(verbosity=2, durations=5).run(suite)
    except SystemExit:
        return [f"a test in {folder} ended the whole run"]
    failed = len(result.failures) + len(result.errors) + len(result.unexpectedSuccesses)
    numbers = f"{result.testsRun} tests, {len(result.skipped)} skipped, {failed} failed"
    skipped = [f"- {test}: {reason}" for test, reason in result.skipped]
    with summary.open("a", encoding="utf-8") as page:
        page.write("\n".join([f"### {folder}: {numbers}", "", *skipped, ""]))
    return loader.empty + ([] if result.wasSuccessful() else [f"{folder}: {numbers}"])


def main(arguments):
    """
    Args:
        arguments: Nothing to print the list of folders, else a folder and the summary file.

    Returns:
        The exit code.
    """
    if not arguments:
        print(f"list={json.dumps(folders())}")
        return 0
    folder, summary = arguments
    reasons = run(Path(folder), Path(summary))
    for reason in reasons:
        print(f"::error::{reason}")
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
