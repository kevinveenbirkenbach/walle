import json
import os
import statistics
import sys
import time
import tomllib
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import chat_store
import findings
import mood_reader
import remote
import thumbs
import usage_log

SETTINGS = Path(__file__).with_name("settings.toml")
USAGE = "Usage: model_strategy.py run | show"
UNKNOWN = chat_store.Session("unknown", "?", None)


def total(rows):
    return round(sum(row["usd"] for row in rows if row["usd"] is not None), 2)


def grouped(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[row[key]].append(row)
    return groups


def middle(rows, key):
    values = [row[key] for row in rows if row[key] is not None]
    return round(statistics.median(values), 1) if values else None


def priced(calls, sessions, prices):
    """Args:
        calls: the calls of the log.
        sessions: the sessions by ID.
        prices: the price list.

    Returns:
        One row for each call, oldest first.
    """
    rows = []
    for call in sorted(calls, key=lambda call: call.at):
        session = sessions[call.session] if call.session in sessions else UNKNOWN
        rows.append({
            "at": call.at, "model": call.model, "seconds": call.seconds, "size": call.tokens.get("in"),
            "usd": usage_log.dollars(prices, call), "source": session.source, "title": session.title,
            "room": session.room,
        })
    return rows


def mood_of(said, chat_rows, mood):
    """Args:
        said: time and words of each message of the operator.
        chat_rows: the calls in his chat, oldest first.
        mood: the settings of the mood.

    Returns:
        Only counts, by the model that had answered last. No word of a message is in it.
    """
    marks, unread = mood_reader.labels([words for _, words in said], mood)
    times = [row["at"] for row in chat_rows]
    counts = {mood["good"]: Counter(), mood["bad"]: Counter(), mood["neutral"]: Counter()}
    for (at, _), mark in zip(said, marks, strict=True):
        place = bisect_left(times, at)
        counts[mark][chat_rows[place - 1]["model"] if place else "unknown"] += 1
    return {
        "messages": len(said), "praise": dict(counts[mood["good"]]), "corrections": dict(counts[mood["bad"]]),
        "unread": unread,
    }


def thumbs_of(chat, since, rules):
    try:
        return thumbs.count(chat, since, rules)
    except remote.Unread as error:
        return {"unread": str(error)}


def measured(settings, chat, now):
    """Args:
        settings: the settings of the program.
        chat: room and operator of the private file.
        now: the time of this look.

    Returns:
        The numbers of the last 24 hours.
    """
    since = now - findings.DAY
    usage = usage_log.read(Path(settings["logs"]), since)
    sessions, said = chat_store.read(Path(settings["database"]), chat, since, settings["mood"])
    prices = json.loads(Path(settings["prices"]).read_text(encoding="utf-8"))
    rows = priced(usage.calls, sessions, prices)
    in_chat = [row for row in rows if row["source"] == "matrix" and row["room"] == chat["room"]]
    jobs = grouped([row for row in rows if row["source"] == "cron"], "title")
    dearest = Counter({name: total(own) for name, own in jobs.items()}).most_common(settings["limits"]["jobs"])
    models = {
        name: {
            "calls": len(own), "usd": total(own), "median_s": middle(own, "seconds"), "median_in": middle(own, "size"),
        }
        for name, own in grouped(rows, "model").items()
    }
    return {
        "at": datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds"),
        "usd_by_source": {name: total(own) for name, own in grouped(rows, "source").items()},
        "unpriced_calls": sum(row["usd"] is None for row in rows), "models": models, "jobs": dict(dearest),
        "chat": {"calls": len(in_chat), "median_s": middle(in_chat, "seconds")},
        "limited_hours": len(usage.limited), "switches": usage.switches,
        "mood": mood_of(said, in_chat, settings["mood"]), "thumbs": thumbs_of(chat, since, settings["thumbs"]),
    }


def private_chat(home):
    path = home / "chat.toml"
    if not path.exists():
        raise SystemExit(f"{path} is missing. Write room and operator into it, as references/strategy.md says.")
    return tomllib.loads(path.read_text(encoding="utf-8"))


def told_before(path):
    """Args:
        path: the state file.

    Returns:
        When each finding was told. A damaged file counts as empty: the worst is that a finding is told again.
    """
    try:
        told = json.loads(path.read_text(encoding="utf-8"))["told"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    is_whole = isinstance(told, dict) and all(isinstance(at, (int, float)) for at in told.values())
    return told if is_whole else {}


def keep(home, row, told):
    with (home / "history.jsonl").open("a", encoding="utf-8") as history:
        history.write(json.dumps(row, ensure_ascii=False) + "\n")
    fresh = home / "state.new"
    fresh.write_text(json.dumps({"told": told}, ensure_ascii=False), encoding="utf-8")
    fresh.replace(home / "state.json")


def main(arguments, path):
    """Args:
        arguments: the words after the name of the program.
        path: the settings file.

    Returns:
        The exit code. `run` wakes the agent only for a new finding, `show` prints the day and writes nothing.
    """
    if arguments not in (["run"], ["show"]):
        raise SystemExit(USAGE)
    os.umask(0o077)
    settings, now = tomllib.loads(path.read_text(encoding="utf-8")), time.time()
    home = Path(settings["state"])
    day = measured(settings, private_chat(home), now)
    row = day | {"found": findings.of_day(day, settings["limits"])}
    if arguments == ["show"]:
        print(json.dumps(row, ensure_ascii=False, indent=1))
        return 0
    told = told_before(home / "state.json")
    new = findings.fresh(row["found"], told, now, settings["limits"])
    keep(home, row, told | dict.fromkeys(new, now))
    print(json.dumps({"new": new, "day": day} if new else {"wakeAgent": False}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], SETTINGS))
