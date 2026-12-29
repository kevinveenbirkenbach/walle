import contextlib
import fcntl
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from walle_reader.answer import STOP, Finding
from walle_reader.table import SettingsError, Waits

DAY = 86400
SQL = Path(__file__).parent / "sql"
QUERIES = {path.relative_to(SQL).with_suffix("").as_posix(): path.read_text(encoding="utf-8") for path in SQL.rglob("*.sql")}
CREATE = ("answer/create", "question/create", "change/create")


@dataclass(frozen=True)
class Kept:
    """Args:
        reader: name of the model that read the change.
        writers: names of the models that wrote it.
        findings: what it found.
    """

    reader: str
    writers: tuple
    findings: tuple


class Store:
    def __init__(self, folder):
        """Args:
            folder: where the answers lie; it is made when it is new.

        Raises:
            SettingsError: it cannot be used.
        """
        self.folder = Path(folder)
        try:
            self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.lines = sqlite3.connect(self.folder / "answers.db", timeout=30, isolation_level=None)
            for name in CREATE:
                self.lines.execute(QUERIES[name])
        except (OSError, sqlite3.Error) as error:
            raise SettingsError(f"{folder} cannot be used: {error}") from error

    @contextlib.contextmanager
    def alone(self):
        """Yields:
            Nothing, while no other reading runs.

        Raises:
            Waits: one runs already.
        """
        with (self.folder / "lock").open("w", encoding="ascii") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise Waits("Another change is being read right now.") from error
            yield

    def answer(self, ask):
        """Args:
            ask: what the caller wants to know.

        Returns:
            What was found in exactly this commit against this base and for this purpose, or None. A commit that was
            held back stays held back, also when the project moved on or the purpose has other words.
        """
        row = self.lines.execute(QUERIES["answer/get"], (ask.commit, ask.base, ask.purpose)).fetchone()
        if row is None:
            return None
        return Kept(row[0], tuple(json.loads(row[1])), tuple(Finding(**each) for each in json.loads(row[2])))

    def keep(self, ask, kept):
        """Args:
            ask: what the caller wanted to know.
            kept: what was found.
        """
        stops = sum(1 for each in kept.findings if each.grade == STOP)
        found = json.dumps([each.raw() for each in kept.findings])
        row = (ask.commit, ask.base, ask.purpose, ask.name, kept.reader, json.dumps(kept.writers), found, stops, 1)
        self.lines.execute(QUERIES["answer/put"], row)

    def held(self, name):
        """Args:
            name: name of a change.

        Returns:
            How many states of it were held back since somebody last said "again".
        """
        (count,) = self.lines.execute(QUERIES["answer/held"], (name,)).fetchone()
        return count

    def again(self, name):
        """Args:
            name: name of a change that is read again from the start, also the commit that was held back last.
        """
        self.lines.execute(QUERIES["answer/again"], (name,))

    def ask(self, model, now, most):
        """Args:
            model: name of the model that is about to be asked.
            now: Unix time.
            most: questions of one day.

        Raises:
            Waits: that many were asked within the last 24 hours.
        """
        self.lines.execute(QUERIES["question/trim"], (now - DAY, now))
        (count,) = self.lines.execute(QUERIES["question/count"]).fetchone()
        if count >= most:
            raise Waits("The questions of today are used up.")
        self.lines.execute(QUERIES["question/add"], (now, model))

    def note(self, name, now, reason):
        """Args:
            name: name of a change.
            now: Unix time.
            reason: why it waits, or "" when it does not.
        """
        self.lines.execute(QUERIES["change/put"], (name, now, reason))

    def waiting(self, since):
        """Args:
            since: Unix time; a change nobody asked about since then is left out.

        Returns:
            Pairs of a name and why that change waits.
        """
        return self.lines.execute(QUERIES["change/waiting"], (since,)).fetchall()

    def close(self):
        self.lines.close()
