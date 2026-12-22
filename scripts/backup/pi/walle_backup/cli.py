from __future__ import annotations

import argparse
import datetime
import os
import sys
from pathlib import Path

from . import news, night, restore, second, trial, withdrawn
from .box import Box
from .config import Config, load, note, read_state
from .repo import Repo
from .run import Failure, named, single


def prepare(config: Config) -> str:
    """Args:
        config: the settings.

    Returns:
        Whether the folder holds copies already or was set up now, and a warning when it lies on the system disk.

    Raises:
        Failure: when the folder is missing, can be seen by walle, holds other files or belongs to another key.
    """
    folder = Path(config.folder)
    if not folder.is_dir():
        raise Failure(f"{folder} is no folder; connect the data disk or change BACKUP_DIR")
    Box(config.box, config.project).shut_out(folder)
    folder.chmod(0o700)
    repo = Repo(config.folder)
    if (folder / "config").is_file():
        copies = [copy for copy in repo.copies() if copy.good]
        done = f"OK: {folder} holds {len(copies)} good copies and the key opens them"
    elif {path.name for path in folder.iterdir()} - {withdrawn.NAME, night.RESERVE}:
        raise Failure(f"{folder} holds other files and no copies; give the copies an empty folder of their own")
    else:
        copies = []
        repo.restic("init")
        done = f"OK: {folder} is ready for the first copy"
    if not read_state()["installed"]:
        note({"installed": datetime.datetime.now().astimezone().isoformat()})
    if copies:
        note({"newest": copies[-1].time.isoformat()})
    withdrawn.keep({}, folder)
    if copies:
        done += f"; the newest is from {copies[-1].name}"
    if folder.stat().st_dev == Path("/").stat().st_dev:
        done += f"\nWARNING: {folder} lies on the system disk of the Pi, so one broken disk takes walle and his copies"
    return done


def listing(config: Config) -> str:
    """Args:
        config: the settings.

    Returns:
        One line per copy: its date, its time and whether it is good.
    """
    copies = Repo(config.folder).copies()
    if not copies:
        return "no copies yet; make backup-now makes the first one"
    rows = [f"{copy.name}  {'good' if copy.good else 'NOT GOOD'}  {copy.kind}" for copy in copies]
    return "\n".join(["DATE              STATE  KIND", *rows])


def recover(config: Config) -> None:
    """Args:
        config: the settings.

    Raises:
        Failure: when a restore was cut off and the state before cannot be brought back; the news tell it.
    """
    try:
        cut = restore.undo(config)
    except Failure as error:
        note({"stuck": error.short})
        raise
    if cut:
        note({"cut": datetime.datetime.now().astimezone().isoformat()})
    if read_state()["stuck"]:
        note({"stuck": ""})


def settle(config: Config) -> None:
    """Args:
        config: the settings.

    Raises:
        Failure: when what a killed run left behind cannot be put in order.
    """
    recover(config)
    if (Path(config.folder) / "config").is_file():
        Repo(config.folder).unlock()


def watch(config: Config) -> str:
    """Args:
        config: the settings.

    Returns:
        What the hourly look found.
    """
    now = datetime.datetime.now().astimezone()
    withdrawn.collect(config)
    late = ""
    try:
        with single():
            settle(config)
            state = read_state()
            if state["second"]["why"] or (state["unsent"] and config.second != second.NONE):
                second.send(config)
    except Failure as error:
        late = f"; {error}"
    return news.report(config, read_state(), now) + late


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="walle-backup")
    steps = top.add_subparsers(dest="step", required=True)
    for name in ("prepare", "night", "now", "watch", "monthly", "list", "status", "news-test"):
        steps.add_parser(name)
    for name in ("test", "plan"):
        steps.add_parser(name).add_argument("day")
    bring = steps.add_parser("restore")
    bring.add_argument("day")
    bring.add_argument("typed")
    steps.add_parser("fetch").add_argument("month")
    return top


def greet(config: Config) -> str:
    if config.news == second.NONE:
        raise Failure("BACKUP_NEWS is none, so no message can be sent")
    news.tell(config, "Backup of walle: this is a test. The next message comes only when something is wrong.")
    return "OK: the test message was taken"


def run(config: Config, args: argparse.Namespace) -> str:
    """Args:
        config: the settings.
        args: the step and its values.

    Returns:
        What to print.
    """
    looks = {
        "list": lambda: listing(config),
        "status": lambda: news.status(config, read_state(), datetime.datetime.now().astimezone()),
        "plan": lambda: restore.plan(config, args.day),
        "watch": lambda: watch(config),
        "news-test": lambda: greet(config),
    }
    works = {
        "prepare": lambda: prepare(config),
        "night": lambda: night.night(config, again=False),
        "now": lambda: night.night(config, again=True),
        "monthly": lambda: trial.trial(config, "newest"),
        "test": lambda: trial.trial(config, args.day),
        "restore": lambda: restore.restore(config, args.day, args.typed),
        "fetch": lambda: second.fetch(config, args.month),
    }
    if args.step in looks:
        return looks[args.step]()
    with single():
        settle(config)
        return works[args.step]()


def main() -> None:
    os.umask(0o077)
    args = parser().parse_args()
    try:
        with named():
            print(run(load(), args))
    except Failure as error:
        print(f"FAIL: {error}", file=sys.stderr)
        sys.exit(1)
