import argparse
import json
import statistics
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

DAY = 86400
POLLS = 3
GAP = 900


@dataclass(frozen=True)
class Limit:
    """Args:
        key: value of a row.
        sign: 1 when high values are bad, -1 when low ones are.
        start: value at which a spell begins.
        end: value at which it is over; the space between keeps one spell from counting as many.
    """

    key: str
    sign: int
    start: float
    end: float


HOT = Limit("temp", 1, 78, 73)
SHORT = Limit("free_mb", -1, 1000, 1500)


def read(path, since):
    """Args:
        path: the track, one JSON object per line.
        since: seconds since 1970 of the oldest row that counts.

    Returns:
        The rows, oldest first; a damaged line is left out.
    """
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row["at"] >= since:
            rows.append(row)
    return rows


def stretches(rows):
    """Returns:
        The rows in runs without a gap, because nobody knows what happened in one.
    """
    runs = []
    for row in rows:
        if not runs or row["at"] - runs[-1][-1]["at"] > GAP:
            runs.append([])
        runs[-1].append(row)
    return runs


def marked(run, limit):
    """Args:
        run: rows without a gap.
        limit: what counts as bad.

    Returns:
        The spells, each a list of its rows. The median of the last polls decides, so one outlier starts none.
    """
    spells, is_open = [], False
    for index, row in enumerate(run):
        middle = limit.sign * statistics.median(one[limit.key] for one in run[max(0, index + 1 - POLLS) : index + 1])
        bound = limit.sign * (limit.end if is_open else limit.start)
        if middle < bound:
            is_open = False
            continue
        if not is_open:
            spells.append([])
        is_open = True
        spells[-1].append(row)
    return spells


def names(row):
    if row["models"] is None:
        return ["unknown"]
    return row["models"] if row["models"] else ["none"]


def summary(rows, limit):
    known = [row for row in rows if row[limit.key] is not None]
    spells = [spell for run in stretches(known) for spell in marked(run, limit)]
    bad = [row for spell in spells for row in spell]
    worst = max((row[limit.key] for row in known), key=lambda value: limit.sign * value, default=None)
    models = Counter(name for row in bad for name in names(row))
    return {"known": len(known), "spells": len(spells), "readings": len(bad), "worst": worst, "models": dict(models)}


def report(rows):
    """Args:
        rows: result of read.

    Returns:
        How often it was hot or short of memory, and which models were loaded then.
    """
    return {
        "readings": len(rows),
        "hot": summary(rows, HOT),
        "short_of_memory": summary(rows, SHORT),
        "unloaded": dict(Counter(name for row in rows for name in row["unloaded"])),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--track", type=Path, required=True)
    parser.add_argument("--days", type=float, required=True)
    args = parser.parse_args()
    if not args.track.exists():
        raise SystemExit(f"FAIL: {args.track} is missing. Set the job up as SKILL.md says, then ask again.")
    print(json.dumps({"days": args.days, **report(read(args.track, time.time() - args.days * DAY))}, indent=1))


if __name__ == "__main__":
    main()
