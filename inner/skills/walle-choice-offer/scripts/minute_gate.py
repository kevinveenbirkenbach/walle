import json
import subprocess
import sys
import time

import notebook
from choice_offer import HOME

LOOK = (
    "sudo -n docker exec --user hermes hermes python3 -B "
    "/opt/data/skills/charter/walle-choice-offer/scripts/choice_offer.py watch"
)
LONGEST_LOOK = 44
FIRST_REST = 60
LONGEST_REST = 900
TELL_AT = 3
QUIET = {"wakeAgent": False}
USAGE = "Usage: minute_gate.py ROUTE... (the approved command that runs its last word in the box)"


def is_read(home, route):
    """Args:
        home: the private folder of the skill.
        route: the words of the approved route into the box. The fixed look is added as the last one.

    Returns:
        Whether the look read every question just now. Nothing that the route prints is passed on.
    """
    started = time.time()
    try:
        done = subprocess.run(
            [*route, LOOK], stdin=subprocess.DEVNULL, capture_output=True, timeout=LONGEST_LOOK, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    with notebook.opened(home) as book:
        return done.returncode == 0 and book["checked"] >= started


def note(book, is_whole, now):
    if is_whole:
        book |= {"failures": 0, "retry": 0}
        return
    book["failures"] += 1
    book["retry"] = now + min(LONGEST_REST, FIRST_REST * 2 ** min(book["failures"] - 1, 4))
    if book["failures"] == TELL_AT:
        book["incident"] = "answers_unreadable"


def taken(book):
    """Args:
        book: the book; what is told leaves it, so that nothing is told twice.

    Returns:
        The report for the timetable.
    """
    report = {"answers": list(book["pending"].values())} if book["pending"] else {}
    if book["incident"]:
        report["incident"] = book["incident"]
    book |= {"pending": {}, "incident": ""}
    return {"wakeAgent": True, **report} if report else QUIET


def gate(home, route):
    """Args:
        home: the private folder of the skill.
        route: the words of the approved route into the box.

    Returns:
        The report for the timetable. Without an open question, or in a rest after a failure, the route is not used.
    """
    with notebook.opened(home) as book:
        is_due = bool(book["questions"]) and time.time() >= book["retry"]
    is_whole = is_due and is_read(home, route)
    with notebook.opened(home) as book:
        if is_due:
            note(book, is_whole, time.time())
        return taken(book)


def main(route, home):
    if not route:
        raise SystemExit(USAGE)
    try:
        print(json.dumps(gate(home, route), ensure_ascii=False))
    except notebook.Refused as error:
        print(f"FAIL: {error}. Correct this, then run the same command again.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], HOME))
