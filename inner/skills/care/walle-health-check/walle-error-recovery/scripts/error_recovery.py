import json
import re
import sys
import time
import tomllib
from pathlib import Path

import history
import probe
from archive import FalseOk, Finding
from casebook import Busy, Casebook, locked

SETTINGS = Path(__file__).resolve().parents[1] / "settings.toml"
QUIET = {"wakeAgent": False}
USAGE = "Usage: error_recovery.py scan | look | close INCIDENT fixed|handed_over"


def gathered(book, settings, now):
    """Args:
        book: the casebook, which learns the new failures.
        settings: the settings of the skill.
        now: the time of this scan.

    Returns:
        The history. What the scanner could not read counts as a failure of the scanner itself.
    """
    patterns = tuple(re.compile(text, re.IGNORECASE | re.DOTALL) for text in settings["false_ok"]["patterns"])
    false_ok = FalseOk(patterns, settings["false_ok"]["longest"])
    found = history.read(Path(settings["cron"]), book.since(now), false_ok)
    found.awake.add(history.SCANNER)
    if book.is_damaged:
        found.broken.append("state")
    what = Finding("source", None, "") if found.broken or found.unread else history.CLEAN
    found.runs.append(history.Run(history.SCANNER, now, now, what))
    failed = history.faults(found.runs)
    clean = history.clean_times(found.runs, failed)
    book.end_unanswered(clean, now)
    for fault in failed:
        book.take(fault)
    book.settle(clean)
    return found


def report(book, settings, now):
    found = gathered(book, settings, now)
    waiting = book.waiting(found.awake)
    down = probe.unreachable(settings["probes"], settings["limits"]["tries"]) if waiting else []
    book.check(waiting, not down)
    incidents = book.tell(found.awake, now)
    book.tidy(now)
    if not incidents:
        return QUIET
    return {
        "wakeAgent": True, "incidents": incidents, "unreachable": down, "unread_records": found.unread,
        "broken_sources": found.broken,
    }


def scan(home, settings):
    try:
        with locked(home):
            book = Casebook(home, settings["limits"])
            result = report(book, settings, time.time())
            book.save()
    except Busy:
        return QUIET
    return result


def look(home, settings):
    """Args:
        home: the private folder of the skill, which is only read.
        settings: the settings of the skill.

    Returns:
        Every incident that is not over, without a request to the network and without a change.
    """
    book = Casebook(home, settings["limits"])
    found = gathered(book, settings, time.time())
    return {"incidents": book.unsettled(), "unread_records": found.unread, "broken_sources": found.broken}


def close(home, settings, name, result):
    with locked(home):
        book = Casebook(home, settings["limits"])
        book.close(name, result)
        book.save()
    return {"id": name, "status": result}


def main(arguments, path):
    """Args:
        arguments: the words after the name of the program.
        path: the settings file.

    Returns:
        The exit code. The last line of the output is one JSON object.
    """
    settings = tomllib.loads(path.read_text(encoding="utf-8"))
    home = Path(settings["state"])
    match arguments:
        case ["scan"]:
            result = scan(home, settings)
        case ["look"]:
            result = look(home, settings)
        case ["close", name, said]:
            result = close(home, settings, name, said)
        case _:
            raise SystemExit(USAGE)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], SETTINGS))
