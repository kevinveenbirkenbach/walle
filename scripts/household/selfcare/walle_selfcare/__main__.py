import argparse
import contextlib
import signal
import sqlite3
import sys
import time
from pathlib import Path

from walle_selfcare import config, lookout, why
from walle_selfcare.memory.tasks import START
from walle_selfcare.memory.tasks import TASKS as MEMORY
from walle_selfcare.message import EVERY_WAY, request, send
from walle_selfcare.pi import commands, sensors
from walle_selfcare.pi.watch import Watch
from walle_selfcare.shell import CommandError, note
from walle_selfcare.store import NAME, Store, beside, with_store

FAILURES = (config.ConfigError, CommandError, lookout.SignError, OSError, sqlite3.Error)
ON_PI = ("watch", "sign", "goodbye", "why", "check", "release", *MEMORY)
HEAR_SECONDS = 10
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
    tasks.choices[START].add_argument("--program", required=True)
    tasks.add_parser("judge").add_argument("--signs", type=Path, required=True)
    tasks.add_parser("greet")
    for task in tasks.choices.values():
        task.add_argument("--etc", type=Path, required=True)
    tasks.add_parser("hear").add_argument("kind", choices=sorted(lookout.KINDS))
    for task in tasks.choices.values():
        task.add_argument("--var", type=Path, required=True)
    return parser.parse_args()


def on_pi(place, now):
    """Args:
        place: the parsed command line.
        now: Unix time.

    Returns:
        True when the task succeeded.
    """
    if place.task == "release":
        return with_store(place, lambda store: commands.release(place, store, now))
    if place.task in MEMORY:
        beside(place, lambda store: MEMORY[place.task](place, store))
        return True
    table = config.load(place.etc / "pi.toml", config.PI)
    if place.task == "sign":
        return beside(place, lambda store: commands.sign(place, table, store, now))
    if place.task == "watch":
        with_store(place, lambda store: Watch(place, table, store, now).run())
    elif place.task == "goodbye":
        with_store(place, lambda store: commands.goodbye(place, table, store, now))
    elif place.task == "check":
        commands.check(place, table, now)
    else:
        with contextlib.closing(Store(place.var / NAME)) as store:
            tell_why(place, table["why"]["silent_minutes"], store, now)
    return True


def tell_why(place, minutes, store, now):
    """Args:
        place: holds root of this Pi.
        minutes: shorter silences do not count.
        store: the open value file.
        now: Unix time.
    """
    boot, up = sensors.boot(place.root)
    rsts, power_reset = sensors.resets(place.root)
    here = {"at": now, "boot": boot, "up": up, "rsts": rsts, "power_reset": power_reset}
    _, lines = why.explain(store, minutes, here)
    print("\n".join(f"{line}." for line in lines))


def on_lookout(place, now):
    """Args:
        place: the parsed command line.
        now: Unix time.

    Returns:
        True when the task succeeded.
    """
    if place.task == "hear":
        sign = None
        if place.kind != "locked":
            signal.alarm(HEAR_SECONDS)
            sign = lookout.read_sign(sys.stdin.read(lookout.MOST))
            signal.alarm(0)
        with lookout.Memory(place.var / "signs.json", lookout.SIGNS) as state:
            lookout.hear(state, sign, now)
        return True
    table = config.load(place.etc / "lookout.toml", config.LOOKOUT)
    token = config.secret(place.etc / "token")
    if place.task == "judge":
        memory = lookout.Memory(place.var / "told.json", lookout.TOLD)
        return lookout.watch(lookout.heard(place.signs), memory, table, token, now)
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
