import argparse
import sqlite3
import sys
import time
from pathlib import Path

from walle_selfcare import config, lookout, why
from walle_selfcare.message import EVERY_WAY, request, send
from walle_selfcare.pi import commands, sensors
from walle_selfcare.pi.watch import Watch
from walle_selfcare.shell import CommandError, note
from walle_selfcare.store import Store, broken

FAILURES = (config.ConfigError, CommandError, lookout.SignError, OSError, sqlite3.Error)
ON_PI = ("watch", "sign", "goodbye", "why", "check", "release")
HELLO = "Hello, I watch over walle from now on. This is only a test message."


def arguments():
    """Returns:
        The parsed command line; every argument is required.
    """
    parser = argparse.ArgumentParser(prog="walle_selfcare")
    tasks = parser.add_subparsers(dest="task", required=True)
    for name in ON_PI:
        task = tasks.add_parser(name)
        task.add_argument("--root", type=Path, required=True)
        task.add_argument("--instance", required=True)
        task.add_argument("--project", required=True)
    tasks.add_parser("hear").add_argument("kind", choices=sorted(lookout.KINDS))
    tasks.add_parser("judge")
    tasks.add_parser("greet")
    for task in tasks.choices.values():
        task.add_argument("--etc", type=Path, required=True)
        task.add_argument("--var", type=Path, required=True)
    return parser.parse_args()


def on_pi(place, now):
    """Args:
        place: the parsed command line.
        now: Unix time.

    Returns:
        True when the task succeeded.
    """
    table = config.load(place.etc / "pi.toml", config.PI)
    if place.task == "check":
        commands.check(place, table, now)
        return True
    store = Store(place.var / "values.db")
    try:
        if place.task == "watch":
            Watch(place, table, store, now).run()
        elif place.task == "sign":
            return commands.sign(place, table, store, now)
        elif place.task == "goodbye":
            commands.goodbye(place, table, store, now)
        elif place.task == "release":
            return commands.release(place, store)
        else:
            boot, up = sensors.boot(place.root)
            here = {"at": now, "boot": boot, "up": up}
            _, lines = why.explain(store, table["why"]["silent_minutes"], here)
            print("\n".join(f"{line}." for line in lines))
    except sqlite3.DatabaseError as error:
        if broken(error):
            store.close()
            store.set_aside()
        raise
    finally:
        store.close()
    return True


def on_lookout(place, now):
    """Args:
        place: the parsed command line.
        now: Unix time.

    Returns:
        True when the task succeeded.
    """
    memory = lookout.Memory(place.var / "signs.json")
    if place.task == "hear":
        sign = None
        if place.kind != "locked":
            sign = lookout.read_sign(sys.stdin.read(lookout.MOST))
        with memory as state:
            lookout.hear(state, sign, now)
        return True
    table = config.load(place.etc / "lookout.toml", config.LOOKOUT)
    token = config.secret(place.etc / "token")
    if place.task == "judge":
        return lookout.watch(memory, table, token, now)
    if table["router"] and not lookout.router_answers(table["router"]):
        raise config.ConfigError(f"router {table['router']} does not answer a ping")
    send(request(table["message"], token, HELLO, f"walle-hello-{now}"), EVERY_WAY)
    return True


def main():
    """Returns:
        Exit status: 0 for success, 1 for a failure that was named on standard error.
    """
    place = arguments()
    now = int(time.time())
    try:
        good = on_pi(place, now) if place.task in ON_PI else on_lookout(place, now)
    except FAILURES as error:
        note(f"FAIL: {error}")
        return 1
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
