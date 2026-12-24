import contextlib
import json
import sqlite3

from walle_selfcare.shell import note

DAYS = 7
DAY = 86400
NAME = "values.db"
SPARE = "run/walle-selfcare"
ALONE = "alone"
LOST = "lost what was before"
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
EVERY_ROW = "INSERT OR REPLACE INTO main.vals SELECT * FROM other.vals ORDER BY rowid"
LAST_ROW = """
INSERT OR REPLACE INTO main.vals SELECT * FROM other.vals
WHERE rowid = (SELECT max(rowid) FROM other.vals)
"""
BOOTS = "INSERT OR REPLACE INTO main.boots SELECT * FROM other.boots"
GOODBYES = "INSERT OR REPLACE INTO main.goodbyes SELECT * FROM other.goodbyes"
STATE = "INSERT OR REPLACE INTO main.state SELECT * FROM other.state"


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


def sound(path):
    """Args:
        path: a value file that exists.

    Returns:
        False when the file itself is damaged.
    """
    try:
        with contextlib.closing(Store(path)) as store:
            (answer,) = store.base.execute("PRAGMA quick_check(1)").fetchone()
            return answer == "ok"
    except sqlite3.Error as error:
        return not broken(error)


def with_store(place, work):
    """Args:
        place: holds root and var of this Pi.
        work: does the task with an open Store.

    Returns:
        What work returned. A disk that takes no values must not switch off the heat
        protection, so the work goes on with a spare file in memory until the disk is back.
    """
    path, spare = place.var / NAME, place.root / SPARE / NAME
    if spare.exists() and not sound(spare):
        note(f"{spare}: is damaged, I go on without it")
        set_aside(spare)
    for lost in (False, True):
        try:
            with contextlib.closing(Store(path)) as store:
                if lost:
                    store.put(LOST, True)
                if spare.exists():
                    store.take(spare, True)
                    spare.unlink()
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
            store.begin_from(path)
        return work(store)


def beside(place, work):
    """Args:
        place: holds root and var of this Pi.
        work: does the task with an open Store.

    Returns:
        What work returned. It may run at the same time as the watcher, so it uses the file
        the watcher uses and never makes, moves or deletes one.
    """
    path, spare = place.var / NAME, place.root / SPARE / NAME
    now = spare if spare.exists() else path
    try:
        with contextlib.closing(Store(now)) as store:
            return work(store)
    except sqlite3.Error as error:
        note(f"{now}: {error}")
    with contextlib.closing(Store(None)) as store:
        store.begin_from(now)
        return work(store)


class Store:
    def __init__(self, path):
        """Args:
            path: the value file, made when it is missing; None for one that is gone after
                this run.
        """
        self.path = path
        self.spare = False
        self.base = self.open()

    def open(self):
        """Returns:
            A connection that syncs every statement to the disk.
        """
        name = ":memory:" if self.path is None else self.path
        base = sqlite3.connect(name, timeout=10, isolation_level=None)
        base.row_factory = sqlite3.Row
        try:
            base.execute("PRAGMA synchronous = FULL")
            base.executescript(TABLES)
        except sqlite3.DatabaseError:
            base.close()
            raise
        return base

    def begin_from(self, path):
        """Args:
            path: value file that takes no values; when it cannot even be read, this one is
                marked as alone.
        """
        try:
            self.take(path, False)
        except sqlite3.Error:
            self.put(ALONE, True)
            self.put(LOST, True)

    def take(self, path, whole):
        """Args:
            path: value file whose content goes on in this one, all of it or nothing.
            whole: True for every row of values, False for the last one.
        """
        self.base.execute("ATTACH ? AS other", [str(path)])
        try:
            with self.base:
                self.base.execute("BEGIN")
                self.base.execute(EVERY_ROW if whole else LAST_ROW)
                self.base.execute(BOOTS)
                self.base.execute(GOODBYES)
                if self.other(ALONE):
                    ours = [*(self.get("paused") or []), *(self.other("paused") or [])]
                    self.put("paused", sorted(set(ours)))
                else:
                    self.base.execute(STATE)
        finally:
            self.base.execute("DETACH other")

    def other(self, name):
        """Args:
            name: name of a state.

        Returns:
            Its value in the other file, or None.
        """
        row = self.base.execute(
            "SELECT value FROM other.state WHERE name = ?", [name]
        ).fetchone()
        return json.loads(row["value"]) if row else None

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
