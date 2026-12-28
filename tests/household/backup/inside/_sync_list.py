import contextlib
import sqlite3
from pathlib import Path

SCRIPT = Path(__file__).with_name("sync_list.sql")


def fill(path):
    with contextlib.closing(sqlite3.connect(path)) as db:
        db.create_function("parent_hash", 1, len, deterministic=True)
        db.executescript(SCRIPT.read_text(encoding="utf-8"))
