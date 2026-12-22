import contextlib
import json
import sqlite3

from walle_selfcare.shell import note

DAYS = 7
DAY = 86400
NAME = "values.db"
SPARE = "run/walle-selfcare"
BROKEN = (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)
COLUMNS = (
    "at",
    "boot",
    "up",
    "temperature",
    "fan",
    "throttled",
    "memory_free",
    "disk_used",
    "disk_errors",
    "step",
    "running",
    "ill",
    "net",
)
TABLES = f"""
CREATE TABLE IF NOT EXISTS vals ({", ".join(COLUMNS)}, UNIQUE (boot, up));
CREATE TABLE IF NOT EXISTS state (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS boots (boot TEXT PRIMARY KEY, seen INTEGER, rsts INTEGER, power_reset INTEGER);
CREATE TABLE IF NOT EXISTS goodbyes (boot TEXT PRIMARY KEY, at INTEGER, kind TEXT, cause TEXT);
"""


def broken(error):
    """Args:
        error: an error of SQLite.

    Returns:
        True when the file itself is damaged, not merely busy or full.
    """
    code = getattr(error, "sqlite_errorcode", None)
    return code is not None and code & 0xFF in BROKEN


def set_aside(path):
    """Args:
        path: a damaged value file; it is kept beside the new one for a look.
    """
    with contextlib.suppress(OSError):
        path.replace(path.with_suffix(".broken"))
        path.with_name(path.name + "-journal").unlink(missing_ok=True)


def carry(source, target):
    """Args:
        source: value file whose states go on in the other one.
        target: the open Store that takes them.
    """
    if not source.exists():
        return
    old = Store(source)
    try:
        states = old.states()
    finally:
        old.close()
    for name, value in states.items():
        target.put(name, value)


def with_store(place, work):
    """Args:
        place: holds root and var of this Pi.
        work: does the task with an open Store.

    Returns:
        What work returned. A disk that takes no values must not switch off the heat
        protection, so the work goes on with a spare file in memory until the disk is back.
    """
    path, spare = place.var / NAME, place.root / SPARE / NAME
    for _ in range(2):
        try:
            with contextlib.closing(Store(path)) as store:
                carry(spare, store)
                spare.unlink(missing_ok=True)
                return work(store)
        except sqlite3.Error as error:
            note(f"{path}: {error}")
            if not broken(error):
                break
            set_aside(path)
    spare.parent.mkdir(mode=0o700, exist_ok=True)
    fresh = not spare.exists()
    with contextlib.closing(Store(spare)) as store:
        store.spare = True
        if fresh:
            with contextlib.suppress(sqlite3.Error):
                carry(path, store)
        return work(store)


class Store:
    def __init__(self, path):
        """Args:
            path: the value file, made when it is missing.
        """
        self.path = path
        self.spare = False
        self.base = self.open()

    def open(self):
        """Returns:
            A connection that syncs every statement to the disk.
        """
        base = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        base.row_factory = sqlite3.Row
        try:
            base.execute("PRAGMA synchronous = FULL")
            base.executescript(TABLES)
        except sqlite3.DatabaseError:
            base.close()
            raise
        return base

    def close(self):
        self.base.close()

    def add(self, row):
        """Args:
            row: one value per name in COLUMNS; a second row of one run replaces the first.
        """
        marks = ", ".join("?" for _ in COLUMNS)
        with self.base:
            self.base.execute("BEGIN")
            self.base.execute(
                f"INSERT OR REPLACE INTO vals ({', '.join(COLUMNS)}) VALUES ({marks})",
                [row[name] for name in COLUMNS],
            )
            self.base.execute("DELETE FROM vals WHERE at < ?", [row["at"] - DAYS * DAY])

    def rows(self):
        """Returns:
            Every kept row as a dict, in the order they were written.
        """
        return [
            dict(row) for row in self.base.execute("SELECT * FROM vals ORDER BY rowid")
        ]

    def last(self):
        """Returns:
            The newest row as a dict, or None.
        """
        row = self.base.execute(
            "SELECT * FROM vals ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None

    def get(self, name):
        """Args:
            name: name of a kept state.

        Returns:
            Its value, or None when it was never put.
        """
        row = self.base.execute(
            "SELECT value FROM state WHERE name = ?", [name]
        ).fetchone()
        return json.loads(row["value"]) if row else None

    def states(self):
        """Returns:
            Every kept state by its name.
        """
        rows = self.base.execute("SELECT name, value FROM state")
        return {row["name"]: json.loads(row["value"]) for row in rows}

    def put(self, name, value):
        """Args:
            name: name of the state.
            value: anything JSON can hold; an unchanged value is not written again.
        """
        text = json.dumps(value, sort_keys=True)
        self.base.execute(
            "INSERT INTO state (name, value) VALUES (?, ?) ON CONFLICT (name)"
            " DO UPDATE SET value = excluded.value WHERE value <> excluded.value",
            [name, text],
        )

    def add_boot(self, boot, now, resets):
        """Args:
            boot: id of this start.
            now: Unix time.
            resets: reset reports of the chip as (rsts, power_reset), each may be None.
        """
        self.base.execute(
            "INSERT OR IGNORE INTO boots VALUES (?, ?, ?, ?)", [boot, now, *resets]
        )
        self.base.execute("DELETE FROM boots WHERE seen < ?", [now - 2 * DAYS * DAY])

    def boot(self, boot):
        """Args:
            boot: id of a start.

        Returns:
            Its row as a dict, or None.
        """
        row = self.base.execute("SELECT * FROM boots WHERE boot = ?", [boot]).fetchone()
        return dict(row) if row else None

    def add_goodbye(self, boot, now, kind, cause):
        """Args:
            boot: id of the start that ends.
            now: Unix time.
            kind: off or restart.
            cause: heat or planned.
        """
        self.base.execute(
            "INSERT OR REPLACE INTO goodbyes VALUES (?, ?, ?, ?)",
            [boot, now, kind, cause],
        )
        self.base.execute("DELETE FROM goodbyes WHERE at < ?", [now - 2 * DAYS * DAY])

    def goodbye(self, boot):
        """Args:
            boot: id of a start.

        Returns:
            Its goodbye as a dict, or None.
        """
        row = self.base.execute(
            "SELECT * FROM goodbyes WHERE boot = ?", [boot]
        ).fetchone()
        return dict(row) if row else None
