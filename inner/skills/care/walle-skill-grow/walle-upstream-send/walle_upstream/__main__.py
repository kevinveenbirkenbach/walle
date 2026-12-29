import argparse
import json
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

from . import inventory
from .record import END, FAULT, START, Busy, alone, note, noted, recorded
from .report import STATE
from .settings import Mistake, load
from .steps.turn import slug_of, take

OWNER_ONLY = 0o077
ALL, NOWHERE = "all", ""


def rows(settings):
    return [
        {"role": entry.role, "fork": slug_of(entry.url), "commit": entry.version}
        for entry in inventory.read(settings.files)
    ]


def check_role(role, known):
    if role not in {row["role"] for row in known}:
        raise Mistake(f"no inventory names a repository for {role}")


def run(settings, args):
    if settings.stop.exists():
        print("The sender is switched off. Run make upstream-on to switch it on.", file=sys.stderr)
        return 0
    with alone(settings.folder):
        text, close = take(settings, args.dry)
        if text:
            print(text, flush=True)
        close()
    return 0


def chosen(planned, roles):
    if roles == [ALL]:
        return planned
    for role in roles:
        check_role(role, planned)
    return [row for row in planned if row["role"] in roles]


def away(folder, planned):
    left = {row["role"] for row in noted(folder) if "role" in row} - {row["role"] for row in planned}
    return [{"role": role, "fork": NOWHERE, "commit": NOWHERE} for role in sorted(left)]


def write_down(folder, what, planned, **facts):
    time = datetime.now(UTC).isoformat()
    note(folder, [{**row, "what": what, "time": time, **facts} for row in planned])


def deploy(settings, args):
    roles = args.roles.split()
    planned = chosen(rows(settings), roles)
    name = uuid.uuid4().hex
    write_down(settings.folder, START, planned, deploy=name)
    status = subprocess.run(args.words, umask=args.umask, check=False).returncode
    if roles == [ALL] and not status:
        planned += away(settings.folder, planned)
    write_down(settings.folder, END, planned, deploy=name, green=not status)
    return status


def fault(settings, args):
    check_role(args.role, rows(settings))
    write_down(settings.folder, FAULT, [{"role": args.role}])
    return 0


def state(settings, _):
    path = settings.folder / "state.json"
    if not path.exists():
        raise Mistake("there was no run yet")
    print(json.dumps(recorded(path, STATE), ensure_ascii=False, sort_keys=True))
    return 0


def off(settings, _):
    settings.stop.touch()
    return 0


def on(settings, _):
    settings.stop.unlink(missing_ok=True)
    return 0


def arguments(argv):
    parser = argparse.ArgumentParser(prog="walle-upstream")
    parser.add_argument("--folder", type=Path, required=True)
    commands = parser.add_subparsers(required=True)
    for work in (run, deploy, fault, state, off, on):
        commands.add_parser(work.__name__).set_defaults(work=work)
    commands.choices["run"].add_argument("--dry", action="store_true")
    commands.choices["deploy"].add_argument("roles")
    commands.choices["deploy"].add_argument("words", nargs="+")
    commands.choices["fault"].add_argument("role")
    return parser.parse_args(argv)


def main(argv):
    args = arguments(argv)
    args.umask = os.umask(OWNER_ONLY)
    try:
        return args.work(load(args.folder), args)
    except Busy:
        print("Another run is at work, so this one does nothing. Run it again when that one has ended.", file=sys.stderr)
        return 0
    except Mistake as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(None))
