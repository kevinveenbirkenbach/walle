import fcntl
import json
import os
from contextlib import contextmanager
from datetime import datetime

from .settings import Mistake, whole

EMPTY = {"forks": {}, "outbox": [], "opened": {}, "halt": "", "told": []}
NEW_FORK = {"told": [], "done": {}, "clean": {}, "open": {}}
AT_HOME = "deploys.jsonl"
START, END, FAULT, SEEN, DAMAGED = "start", "end", "fault", "seen", "damaged"
NEEDS = {
    START: {"role", "fork", "commit", "deploy"},
    END: {"role", "fork", "commit", "deploy", "green"},
    FAULT: {"role"},
    SEEN: set(),
}


class Busy(Exception):
    pass


@contextmanager
def alone(folder):
    """
    Args:
        folder: The folder two runs would share.
    """
    with (folder / "lock").open("a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Busy from error
        yield


def write(path, text):
    draft = path.with_name(f"{path.name}.new")
    with draft.open("w", encoding="utf-8") as file:
        file.write(text)
        file.flush()
        os.fsync(file.fileno())
    os.replace(draft, path)


def recorded(path, keys):
    """
    Args:
        path: A record this program wrote as a whole.
        keys: What has to stand in it.

    Returns:
        Its content.
    """
    try:
        found = json.loads(whole(path))
    except json.JSONDecodeError as error:
        raise Mistake(f"{path} is cut off or damaged") from error
    if not isinstance(found, dict) or found.keys() != keys:
        raise Mistake(f"{path} does not hold what this program writes")
    return found


class Journal:
    def __init__(self, folder, dry):
        self.path = folder / "journal.json"
        self.dry = dry
        self.data = recorded(self.path, EMPTY.keys()) if self.path.exists() else json.loads(json.dumps(EMPTY))

    def fork(self, slug):
        return self.data["forks"].setdefault(slug, json.loads(json.dumps(NEW_FORK)))

    def save(self):
        if not self.dry:
            write(self.path, json.dumps(self.data, indent=2, sort_keys=True))


def note(folder, rows):
    """
    Args:
        folder: The folder of this program at home.
        rows: What is added to the list of deploys and faults.
    """
    path = folder / AT_HOME
    before = path.read_bytes() if path.exists() else b""
    with path.open("a", encoding="utf-8") as file:
        if before and not before.endswith(b"\n"):
            file.write("\n")
        file.writelines(json.dumps(row, sort_keys=True) + "\n" for row in rows)
        file.flush()
        os.fsync(file.fileno())


def understood(line):
    """
    Args:
        line: One line of the list, as bytes.

    Returns:
        Its row with a real time, or a row that says it is damaged.
    """
    try:
        row = json.loads(line.decode("utf-8"))
        missing = NEEDS[row["what"]] - row.keys()
        time = datetime.fromisoformat(row["time"]).astimezone()
    except (ValueError, KeyError, TypeError, OverflowError, AttributeError):
        return {"what": DAMAGED, "time": None}
    return {"what": DAMAGED, "time": None} if missing else {**row, "time": time}


def noted(folder):
    """
    Args:
        folder: The folder of this program at home.

    Returns:
        Every line of the list of deploys and faults, in the order they were written.
    """
    path = folder / AT_HOME
    if not path.exists():
        return []
    lines = path.read_bytes().split(b"\n")
    if len(lines) > 1 and not lines[-1]:
        lines.pop()
    return [understood(line) for line in lines]
