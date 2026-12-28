import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

import board as boards
import checks
import gallery
import letters
import pi_slot
import releases
import station
import steps


def refresh(board: dict) -> None:
    """Compare each waiting job with its files, voices and conditions."""
    for job in board["jobs"].values():
        if job["state"] in ("needs-assets", "ready"):
            job["missing"] = checks.missing(job, checks.PODCAST)
            job["state"] = "needs-assets" if job["missing"] else "ready"


def tick(home: Path, now: float) -> list[str]:
    """Do everything that needs neither a browser nor a model. Each part is saved on its own.

    Args:
        home: the folder of the queue.
        now: the time in seconds.

    Returns:
        New lines for the operator.
    """
    parts = {
        "refresh": refresh,
        "letters": lambda board: letters.step(board, now),
        "pi": lambda board: pi_slot.step(board, home, now),
        "station": lambda board: station.step(board, home, now),
        "releases": lambda board: releases.step(board, now),
        "gallery": gallery.step,
    }
    for name, part in parts.items():
        try:
            with boards.opened(home) as board:
                part(board)
        except (ImportError, OSError, ValueError, KeyError, sqlite3.Error, checks.Bad, boards.Refused) as error:
            day = releases.berlin(now).date()
            with boards.opened(home) as board:
                boards.tell(board, f"broken {name} {day}", f"⚠️ Videowarteschlange, Teil {name}: {type(error).__name__}: {error}")
    with boards.opened(home) as board:
        lines, board["lines"] = board["lines"], []
    return lines


def show(board: dict) -> str:
    lines = []
    for place in boards.PLACES:
        lines.append(f"[{place}]")
        for name in boards.ordered(board, place, boards.STATES):
            job = board["jobs"][name]
            waits = job["missing"] if job["state"] == "needs-assets" else boards.closed(job, "upload") + boards.closed(job, "public")
            lines.append(f"{job['rank']} {name}: {job['state']} {job['order']} {'; '.join(waits)}".rstrip())
    lines += [f"letter {name}: {'answered' if one['answer'] else 'delivered' if one['delivered'] else 'waits'}" for name, one in board["letters"].items()]
    return "\n".join(lines)


def submitted(board: dict, name: str, values: list[str], now: float) -> None:
    job = boards.find(board, name)
    if job["state"] != "assigned" or values != [job["order"]] or job["submitted"]:
        raise boards.Refused("this is not the open order of the job")
    job["submitted"] = now


def running(board: dict, name: str, values: list[str], now: float) -> None:
    job = boards.find(board, name)
    if job["place"] != "station" or job["state"] != "assigned" or not job["submitted"] or not values:
        raise boards.Refused("only a submitted order can run, and only with evidence")
    job.update(state="running", heard=now)
    job["evidence"].append(values[0])


def uploaded(board: dict, name: str, values: list[str], _now: float) -> None:
    releases.note_upload(board, name, values[0], values[1] if len(values) > 1 else "")


def scheduled(board: dict, name: str, values: list[str], _now: float) -> None:
    job = boards.find(board, name)
    if job["state"] != "uploaded-private" or values != [job["date"]] or boards.closed(job, "public"):
        raise boards.Refused("this video may not become public then")
    job["state"] = "scheduled"


def replaced(board: dict, name: str, values: list[str], now: float) -> None:
    releases.note_replacement(board, name, values[0], now)


def preview(board: dict, name: str, values: list[str], _now: float) -> None:
    job = boards.find(board, name)
    job["preview"] = values[0]
    waits = boards.closed(job, "public")
    more = f" Wartet auf: {'; '.join(waits)}" if waits else ""
    boards.tell(board, f"preview {name}", f"▶️ Vorschau „{job['title'] or name}“: {values[0]}{more}")


def boosted(board: dict, name: str, _values: list[str], _now: float) -> None:
    boards.find(board, name)["boost"] = "done"


def delivered(board: dict, name: str, _values: list[str], now: float) -> None:
    if name not in board["letters"] or board["letters"][name]["delivered"]:
        raise boards.Refused("no such waiting letter")
    board["letters"][name]["delivered"] = now


def handed(board: dict, name: str, values: list[str], _now: float) -> None:
    if name not in board["files"]:
        raise boards.Refused("no such file")
    entry = board["files"][name]
    entry["link"] = values[0]
    boards.tell(board, f"handed {name}", f"🎧 {entry['text']} {values[0]}")


MARKS = {mark.__name__: mark for mark in (submitted, running, uploaded, scheduled, replaced, preview, boosted, delivered, handed)}


def deliver(board: dict, name: str, file: str, text: str) -> None:
    if name in board["files"] or name in board["jobs"] or not checks.is_whole(Path(file)):
        raise boards.Refused("the name is taken or the file is missing")
    board["files"][name] = {"file": file, "text": text, "link": ""}


def retry(board: dict, name: str) -> None:
    job = boards.find(board, name)
    if job["state"] != "failed":
        raise boards.Refused(f"{name} is {job['state']}")
    job.update(state="needs-assets", attempts=0, error="", order="", submitted=0, heard=0)


def drop(board: dict, name: str) -> None:
    if boards.find(board, name)["state"] not in ("needs-assets", "ready", "failed"):
        raise boards.Refused("the job was started already")
    del board["jobs"][name]


def mark(args: argparse.Namespace, board: dict, now: float) -> None:
    if args.what not in ("boosted", "delivered") and not args.values:
        raise boards.Refused("the value is missing")
    MARKS[args.what](board, args.name, args.values, now)


CHANGES = {
    "add": lambda args, board, now: boards.add(board, args.name, json.load(sys.stdin)),
    "set": lambda args, board, now: boards.change(board, boards.HOME, args.name, json.load(sys.stdin)),
    "gate": lambda args, board, now: boards.open_gate(board, args.name, args.text, args.evidence),
    "deliver": lambda args, board, now: deliver(board, args.name, args.file, args.text),
    "retry": lambda args, board, now: retry(board, args.name),
    "drop": lambda args, board, now: drop(board, args.name),
    "mark": mark,
}
ANSWERS = {
    "sheet": lambda args, board, now: json.dumps(releases.sheet(board, args.name, now), ensure_ascii=False),
    "next": lambda args, board, now: steps.offer(board, now),
    "show": lambda args, board, now: show(board),
    "letter": lambda args, board, now: letters.write(
        board, boards.HOME, letters.Letter(args.topic, args.hours, sys.stdin.read()), now
    ),
}


def run(args: argparse.Namespace, board: dict, now: float) -> str:
    """Returns:
        What to print.
    """
    if args.command in ANSWERS:
        return ANSWERS[args.command](args, board, now)
    CHANGES[args.command](args, board, now)
    return "ok"


def parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="video_queue.py")
    commands = parser.add_subparsers(dest="command", required=True)
    fields = {
        "tick": [], "next": [], "show": [], "add": ["name"], "set": ["name"], "retry": ["name"], "drop": ["name"],
        "sheet": ["name"], "gate": ["name", "text", "evidence"], "deliver": ["name", "file", "text"],
        "work": ["name", "run"],
    }
    for command, names in fields.items():
        sub = commands.add_parser(command)
        for field in names:
            sub.add_argument(field)
        if command == "work":
            sub.add_argument("lock", type=int)
            sub.add_argument("home", type=Path)
    letter = commands.add_parser("letter")
    letter.add_argument("topic")
    letter.add_argument("hours", type=int)
    marking = commands.add_parser("mark")
    marking.add_argument("name")
    marking.add_argument("what", choices=MARKS)
    marking.add_argument("values", nargs="*")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args, now = parse(argv), time.time()
    if args.command == "tick":
        print("\n".join(tick(boards.HOME, now)), end="")
        return 0
    if args.command == "work":
        pi_slot.work(args.home, args.name, args.run, args.lock)
        with boards.opened(args.home) as board:
            pi_slot.step(board, args.home, time.time())
        return 0
    try:
        with boards.opened(boards.HOME) as board:
            answer = run(args, board, now)
    except (boards.Refused, releases.desk.Refused, checks.Bad, OSError, ValueError) as error:
        print(f"REFUSED: {error}. Run `show`, then correct the command or the job and try again.", file=sys.stderr)
        return 1
    print(answer)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
