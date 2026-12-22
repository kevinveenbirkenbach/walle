import contextlib
import fcntl
import json
import os
import tempfile
from pathlib import Path

from . import DailyError


@contextlib.contextmanager
def locked(folder, name, empty):
    """
    Args:
        folder: folder of the file.
        name: file name without ending.
        empty: content to start with when there is no file yet.

    Returns:
        A context with the content and a function that saves it; nobody else reads or writes until the context ends.
    """
    folder = Path(folder)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / f"{name}.json"
    # Exception: a lock on the data file itself is lost at the first rename, so the lock is a file of its own.
    with open(folder / f"{name}.lock", "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield read(path, empty), lambda content: write(path, content)


def read(path, empty):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty
    except ValueError as error:
        raise DailyError(f"The file {path} is damaged; look at it and move it away.") from error


def write(path, content):
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with open(handle, "w", encoding="utf-8") as target:
            json.dump(content, target, ensure_ascii=False)
            target.flush()
            os.fsync(target.fileno())
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise
