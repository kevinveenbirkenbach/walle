import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).parent
RUN_TIME = re.compile(r" · \w{3} \d+ \d\d:\d\d$")


@dataclass(frozen=True)
class Session:
    """Args:
        source: where it comes from, as matrix or cron.
        title: its title without the time of the run.
        room: the room of the chat, or None.
    """

    source: str
    title: str
    room: str | None


def own_words(text, mood):
    """Args:
        text: a message as Hermes stored it.
        mood: the settings of the mood.

    Returns:
        What the operator wrote himself, or "" when it is not from him or too long to be a remark.
    """
    if len(text) > mood["longest"] or re.search(mood["foreign"], text):
        return ""
    return re.sub(mood["wrapping"], " ", text, flags=re.MULTILINE).strip()


def read(path, chat, since, mood):
    """Args:
        path: the session store, which is only read.
        chat: room and operator of the private file.
        since: seconds; older messages are left out.
        mood: the settings of the mood.

    Returns:
        The sessions by ID, and time and words of each message of the operator. Hermes stores a message again after a
        compaction, with the same time, so each counts once.
    """
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=10)) as database:
        sessions = database.execute((HERE / "sessions.sql").read_text(encoding="utf-8")).fetchall()
        query = (HERE / "messages.sql").read_text(encoding="utf-8")
        messages = database.execute(query, (chat["room"], chat["operator"], since)).fetchall()
    said = {(round(at, 2), own_words(text, mood)) for at, text in messages}
    known = {name: Session(source, RUN_TIME.sub("", title), room) for name, source, title, room in sessions}
    return known, sorted((at, words) for at, words in said if words)
