import copy
import fcntl
import json
import os
from contextlib import contextmanager

EMPTY = {"questions": {}, "pending": {}, "checked": 0, "failures": 0, "retry": 0, "incident": ""}


class Refused(Exception):
    pass


def is_book(book):
    if not isinstance(book, dict) or book.keys() != EMPTY.keys():
        return False
    return isinstance(book["questions"], dict) and isinstance(book["pending"], dict)


def write(path, book):
    fresh = path.with_suffix(".new")
    fresh.write_text(json.dumps(book, ensure_ascii=False, indent=1), encoding="utf-8")
    fresh.replace(path)


def read(path):
    """Args:
        path: the file of the book.

    Returns:
        The book. A damaged one is put aside and a new one says so, else every look would fail again.
    """
    if not path.exists():
        return copy.deepcopy(EMPTY)
    try:
        book = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        book = None
    if is_book(book):
        return book
    path.replace(path.with_suffix(".damaged"))
    book = copy.deepcopy(EMPTY) | {"incident": "book_damaged"}
    write(path, book)
    return book


@contextmanager
def opened(home):
    """Args:
        home: the private folder of the skill.

    Returns:
        The book of open questions. It is saved when the block ends without an error.

    Raises:
        Refused: another account than the owner of the data runs this; its files would lock the owner out.
    """
    if not home.parent.is_dir() or home.parent.stat().st_uid != os.geteuid():
        raise Refused(f"only the owner of {home.parent} may run this")
    os.umask(0o077)
    home.mkdir(exist_ok=True)
    home.chmod(0o700)
    path = home / "questions.json"
    with (home / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        book = read(path)
        before = copy.deepcopy(book)
        yield book
        if book != before:
            write(path, book)
