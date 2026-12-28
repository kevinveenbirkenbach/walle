import hashlib
import json
import os
import signal
import sys
import time
from pathlib import Path

import ballot
import matrix_room
import notebook

HOME = Path("/opt/data/private/choice-offer")
DAY = 86400
WATCH_DAYS = 7
LONGEST_WATCH = 40
OPEN = {"status": "open", "emojis": []}
UNSETTLED = ("open", "conflict")
ENDED = ("edited", "gone", "expired")
USAGE = "Usage: choice_offer.py attach ROOM MESSAGE RESPONDENT | check | watch | show | close ID"


def connected():
    """Returns:
        A client with the server and the key that Hermes itself uses.
    """
    return matrix_room.Client(matrix_room.login.gateway_homeserver(os.environ), matrix_room.key_from(os.environ))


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
    client = connected()
    me = client.whoami()
    if respondent == me or not client.is_member(room, respondent):
        raise ballot.Unfit("the respondent has to be somebody else in this room")
    offered = ballot.attach(client, room, event, me)
    record = {
        "room": room, "event": event, "me": me, "respondent": respondent, "offers": offered, "asked": time.time(),
        "told": OPEN, "seen": OPEN,
    }
    name = name_of(room, event)
    with notebook.opened(home) as book:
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


def look(client, record, now):
    if now - record["asked"] > WATCH_DAYS * DAY:
        return {"status": "expired", "emojis": []}
    return ballot.answer(client, record)


def shown(name, record):
    lines = [record["offers"][emoji] for emoji in record["told"]["emojis"]]
    return {"id": name, "room": record["room"], "event": record["event"], **record["told"], "lines": lines}


def look_at_all(book, client, now):
    """Args:
        book: the book. A new answer waits in it until the gate has told it.
        client: the matrix_room.Client.
        now: the time of this look.

    Returns:
        Whether every question could be read.
    """
    is_whole = True
    for name, record in list(book["questions"].items()):
        try:
            found = look(client, record, now)
        except (matrix_room.MatrixError, AttributeError, KeyError, TypeError):
            is_whole = False
            continue
        if is_news(record, found):
            book["pending"][name] = shown(name, record)
        if found["status"] in ENDED:
            del book["questions"][name]
    return is_whole


def watch(home, now):
    """Args:
        home: the private folder of the skill.
        now: the time of this look.

    Returns:
        That everything was read. The answers stay in the book, so a lost connection loses none.

    Raises:
        MatrixError: a question could not be read; the answers to the others are kept.
    """
    with notebook.opened(home) as book:
        is_whole = not book["questions"] or look_at_all(book, connected(), now)
        if is_whole:
            book["checked"] = now
    if not is_whole:
        raise matrix_room.MatrixError("a question could not be read")
    return {"status": "looked"}


def show(home):
    with notebook.opened(home) as book:
        return {"questions": [shown(name, record) for name, record in book["questions"].items()]}


def close(home, name):
    with notebook.opened(home) as book:
        if name not in book["questions"]:
            raise ballot.Unfit("no open question has this ID")
        del book["questions"][name]
        book["pending"].pop(name, None)
    return {"id": name, "status": "closed"}


def check():
    connected().whoami()
    return {"status": "ready"}


def run(arguments, home):
    match arguments:
        case ["attach", room, event, respondent]:
            return attach(home, room, event, respondent)
        case ["check"]:
            return check()
        case ["watch"]:
            signal.alarm(LONGEST_WATCH)
            return watch(home, time.time())
        case ["show"]:
            return show(home)
        case ["close", name]:
            return close(home, name)
    raise SystemExit(USAGE)


def main(arguments, home):
    try:
        print(json.dumps(run(arguments, home), ensure_ascii=False))
    except (ballot.Unfit, notebook.Refused, matrix_room.MatrixError, matrix_room.sso_core.LoginError) as error:
        print(f"FAIL: {error}. Correct this, then run the same command again.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], HOME))
