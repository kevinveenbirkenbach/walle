from pathlib import PurePosixPath


def is_hidden(path, known):
    """Args:
        path: a new file below the tests.
        known: every file the owner has.

    Returns:
        Whether Python would import one of its folders in place of a test file that is there.
    """
    return any(f"{folder}.py" in known for folder in path.parents)


def file_reason(change, known):
    """Args:
        change: a change below the tests.
        known: every file the owner has.

    Returns:
        Why this file keeps the pull request waiting, or "".
    """
    path = PurePosixPath(change.path)
    if any(each.startswith(f"{path.parent}/") for each in known):
        does = "deletes" if change.new is None else "changes" if change.old else "adds"
        return f"It {does} {path} in a folder with tests you accepted."
    return f"{path} would hide a test you accepted." if is_hidden(path, known) else ""


def test_reasons(known, found, tests):
    """Args:
        known: every file the owner has.
        found: every file the pull request changes.
        tests: folder of the tests.

    Returns:
        Why what it does to the tests keeps it waiting. Only new tests in a folder of their own go live by themselves.
    """
    reasons = [file_reason(change, known) for change in found if change.path.startswith(f"{tests}/")]
    return [reason for reason in reasons if reason]
