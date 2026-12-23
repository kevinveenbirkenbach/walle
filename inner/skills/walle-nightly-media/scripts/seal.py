import hashlib
import json

from failure import Failure
from run_folder import need_file, place, read_file


def sums(paths):
    """Args:
        paths: paths of files.

    Returns:
        The sha256 of each file in hex digits, by its name.

    Raises:
        Failure: a file is missing or empty.
    """
    found = {}
    for path in paths:
        with need_file(path).open("rb") as stream:
            found[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return found


def seal(run, record):
    """Args:
        run: the open run.
        record: sha256 of each result that passed its step, by its name.

    Returns:
        The same record.
    """
    place(run, run.seal.name, json.dumps(record))
    return record


def need_same(record, paths):
    """Args:
        record: sha256 of the files as they passed their step, by name.
        paths: the files as they are now.

    Raises:
        Failure: a file is missing or not the one in the record.
    """
    for name, value in sums(paths).items():
        if record.get(name) != value:
            raise Failure(f"The file {name} was changed after its step.")


def need_sealed(run, paths):
    """Args:
        run: the open run.
        paths: results that must be the ones that passed their step.

    Returns:
        The record of all results that passed their step.

    Raises:
        Failure: the record is missing or a file is not the one in it.
    """
    try:
        record = json.loads(read_file(run.seal))
    except ValueError as error:
        raise Failure(f"The record {run.seal} is not readable.") from error
    need_same(record, paths)
    return record
