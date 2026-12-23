import hashlib
import json

from failure import Failure
from run_folder import place, read_file


def sha256(path):
    """Args:
        path: path of a file.

    Returns:
        Its sha256 in hex digits.
    """
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def seal(run, paths):
    """Args:
        run: the open run.
        paths: the results that just passed their step.

    Returns:
        Path of the record that holds their sha256.
    """
    record = {path.name: sha256(path) for path in paths}
    return place(run, run.seal.name, json.dumps(record))


def need_sealed(run, paths):
    """Args:
        run: the open run.
        paths: results that must be the ones that passed their step.

    Raises:
        Failure: the record is missing or a file is not the one in it.
    """
    try:
        record = json.loads(read_file(run.seal))
    except ValueError as error:
        raise Failure(f"The record {run.seal} is not readable.") from error
    for path in paths:
        if record.get(path.name) != sha256(path):
            raise Failure(f"The file {path} was changed after its step.")
