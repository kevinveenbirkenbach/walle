import fcntl
import hashlib
import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import ballot
import matrix_room

HOME = Path("/opt/data/private/choice-offer")
DAY = 86400
WATCH_DAYS = 7
FAILURES = 10
OPEN = {"status": "open", "emojis": []}
UNSETTLED = ("open", "conflict")
ENDED = ("edited", "gone", "expired")
QUIET = {"wakeAgent": False}
USAGE = "Usage: choice_offer.py attach ROOM MESSAGE RESPONDENT | check | watch | show | close ID"


@contextmanager
def opened(home):
    """Args:
        home: the private folder of the skill.

    Returns:
        The book of open questions. It is saved when the block ends without an error.
    """
    os.umask(0o077)
    home.mkdir(parents=True, exist_ok=True)
    path = home / "questions.json"
    with (home / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        book = json.loads(text) if text else {"questions": {}, "failures": 0, "alarmed": 0}
        yield book
        changed = json.dumps(book, ensure_ascii=False, indent=1)
        if changed != text:
            fresh = path.with_suffix(".new")
            fresh.write_text(changed, encoding="utf-8")
            fresh.replace(path)


def name_of(room, event):
    return hashlib.sha256(f"{room}\n{event}".encode()).hexdigest()[:12]


def attach(home, room, event, respondent):
    """Args:
        home: the private folder of the skill.
        room: ID of the room.
        event: ID of your question.
        respondent: Matrix ID of the one person who may answer.

    Returns:
        The ID of the question and its emojis. From now on the watch follows it.
    """
    server = matrix_room.login.gateway_homeserver(os.environ)
    client = matrix_room.Client(server, matrix_room.key_from(os.environ))
    me = client.whoami()
    if respondent == me or not client.is_member(room, respondent):
        raise ballot.Unfit("the respondent has to be somebody else in this room")
    offered = ballot.attach(client, room, event, me)
    record = {
        "server": server, "room": room, "event": event, "me": me, "respondent": respondent, "offers": offered,
        "asked": time.time(), "told": OPEN, "seen": OPEN,
    }
    name = name_of(room, event)
    with opened(home) as book:
        kept = book["questions"].setdefault(name, record)
        if kept["respondent"] != respondent:
            raise ballot.Unfit("this question already waits for somebody else")
    return {"id": name, "emojis": list(offered)}


def is_news(record, found):
    """Args:
        record: the question; it learns what was seen and what was told.
        found: the newest answer.

    Returns:
        Whether you have to hear of it. Somebody who changes the answer takes one emoji away and sets another, so no
        answer and two answers count only when the next look finds the same.
    """
    is_settled = found["status"] not in UNSETTLED or record["seen"] == found
    record["seen"] = found
    if record["told"] == found or not is_settled:
        return False
    record["told"] = found
    return True


def look(record, key, now):
    if now - record["asked"] > WATCH_DAYS * DAY:
        return {"status": "expired", "emojis": []}
    return ballot.answer(matrix_room.Client(record["server"], key), record)


def shown(name, record):
    lines = [record["offers"][emoji] for emoji in record["told"]["emojis"]]
    return {"id": name, "room": record["room"], "event": record["event"], **record["told"], "lines": lines}


def look_at_all(book, now):
    """Args:
        book: the book of open questions.
        now: the time of this look.

    Returns:
        The new answers, and whether every question could be read.
    """
    news, is_whole, key = [], True, matrix_room.key_from(os.environ)
    for name, record in list(book["questions"].items()):
        try:
            found = look(record, key, now)
        except (matrix_room.MatrixError, AttributeError, KeyError, TypeError):
            is_whole = False
            continue
        if is_news(record, found):
            news.append(shown(name, record))
        if found["status"] in ENDED:
            del book["questions"][name]
    return news, is_whole


def is_alarm(book, is_whole, now):
    book["failures"] = 0 if is_whole else book["failures"] + 1
    if book["failures"] < FAILURES or now - book["alarmed"] < DAY:
        return False
    book["alarmed"] = now
    return True


def watch(home, now):
    """Args:
        home: the private folder of the skill.
        now: the time of this look.

    Returns:
        The report for the timetable. Without an open question nothing is read, neither the vault nor the server.

    Raises:
        SystemExit: the answers were unreadable ten times in a row; told once a day.
    """
    with opened(home) as book:
        if not book["questions"]:
            return QUIET
        try:
            news, is_whole = look_at_all(book, now)
        except matrix_room.MatrixError:
            news, is_whole = [], False
        has_alarm = not news and is_alarm(book, is_whole, now)
    if has_alarm:
        raise SystemExit("FAIL: the answers to your questions could not be read ten times in a row")
    return {"wakeAgent": True, "answers": news} if news else QUIET


def show(home):
    with opened(home) as book:
        return {"questions": [shown(name, record) for name, record in book["questions"].items()]}


def close(home, name):
    with opened(home) as book:
        if name not in book["questions"]:
            raise ballot.Unfit("no open question has this ID")
        del book["questions"][name]
    return {"id": name, "status": "closed"}


def check():
    """Returns:
        That the job can read answers, with nothing but the key from the vault, as the timetable starts it.
    """
    key = matrix_room.key_from(matrix_room.login.vault_environment(os.environ))
    matrix_room.Client(matrix_room.login.gateway_homeserver(os.environ), key).whoami()
    return {"status": "ready"}


def run(arguments, home):
    match arguments:
        case ["attach", room, event, respondent]:
            return attach(home, room, event, respondent)
        case ["check"]:
            return check()
        case ["watch"]:
            return watch(home, time.time())
        case ["show"]:
            return show(home)
        case ["close", name]:
            return close(home, name)
    raise SystemExit(USAGE)


def main(arguments, home):
    try:
        print(json.dumps(run(arguments, home), ensure_ascii=False))
    except (ballot.Unfit, matrix_room.MatrixError, matrix_room.sso_core.LoginError) as error:
        print(f"FAIL: {error}. Correct this, then run the same command again.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], HOME))
