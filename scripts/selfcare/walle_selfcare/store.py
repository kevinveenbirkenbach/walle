import contextlib
import json
import sqlite3

DAYS = 7
DAY = 86400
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
    return getattr(error, "sqlite_errorcode", None) in BROKEN


class Store:
    def __init__(self, path):
        """Args:
            path: the value file; a damaged one is set aside once and a new one begins.
        """
        self.path = path
        try:
            self.base = self.open()
        except sqlite3.DatabaseError as error:
            if not broken(error):
                raise
            self.set_aside()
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

    def set_aside(self):
        self.path.replace(self.path.with_suffix(".broken"))
        journal = self.path.with_name(self.path.name + "-journal")
        with contextlib.suppress(FileNotFoundError):
            journal.unlink()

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
