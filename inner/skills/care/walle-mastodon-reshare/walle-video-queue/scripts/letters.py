import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import board as boards

DATABASE = "file:/opt/data/state.db?mode=ro"
QUESTION = Path(__file__).with_name("find_answers.sql")
TOPIC = re.compile(r"[a-z0-9][a-z0-9.-]{2,59}")
SECRET = re.compile(r"(?i)password\s*[:=]|passwort\s*[:=]|token\s*[:=]|gh[pousr]_\w{20}|BEGIN [A-Z ]*PRIVATE KEY|[\w.+-]+@[\w-]+\.\w+")
HOUR = 3600


@dataclass(frozen=True)
class Letter:
    topic: str
    hours: int
    text: str


def write(board: dict, home: Path, letter: Letter, now: float) -> str:
    """Args:
        board: the board.
        home: the folder of the queue.
        letter: its topic, which Robots names in his answer, the hours an answer may take, and the text, whose first
            line is the subject.
        now: the time in seconds.

    Returns:
        The name of the letter. It waits in letters/ until the step LETTER has delivered it.

    Raises:
        Refused: the topic was used before, or the text holds an address or a secret.
    """
    if not TOPIC.fullmatch(letter.topic):
        raise boards.Refused("the topic needs small letters, digits, dots and hyphens")
    if SECRET.search(letter.text) or not letter.text.strip():
        raise boards.Refused("the letter is empty or holds an address or a secret")
    name = f"{datetime.fromtimestamp(now, timezone.utc):%Y-%m-%d}_{letter.topic}.md"
    (home / "letters").mkdir(exist_ok=True)
    try:
        with (home / "letters" / name).open("x", encoding="utf-8", newline="\n") as file:
            file.write(letter.text)
    except FileExistsError:
        raise boards.Refused(f"{name} exists, a sent letter is never changed") from None
    board["letters"][name] = {"topic": letter.topic, "hours": letter.hours, "delivered": 0, "answer": 0}
    return name


def answer(name: str, since: float) -> int:
    """Returns:
        The number of the first message of Robots that names this topic or order, 0 without one. The message is
        unsigned: it shows that he knows of it, never that a file is good.
    """
    with closing(sqlite3.connect(DATABASE, uri=True, timeout=20)) as database:
        row = database.execute(QUESTION.read_text(encoding="utf-8"), {"since": since, "name": name}).fetchone()
    return row[0] if row else 0


def step(board: dict, now: float) -> None:
    """Look for answers of Robots, and tell the operator once when one is overdue."""
    for job in board["jobs"].values():
        if job["submitted"] and not job["heard"]:
            job["heard"] = answer(job["order"], job["submitted"])
    for name, letter in board["letters"].items():
        if not letter["delivered"] or letter["answer"]:
            continue
        letter["answer"] = answer(letter["topic"], letter["delivered"])
        if not letter["answer"] and now > letter["delivered"] + letter["hours"] * HOUR:
            boards.tell(board, f"late {name}", f"⏳ Robots hat auf „{letter['topic']}“ seit {letter['hours']} Stunden nicht geantwortet.")
