import argparse
import json
import sys
from datetime import UTC, datetime

from . import DailyError, config
from .dav import Cloud
from .shopping import Shopping
from .today import Day
from .vote import Vote


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(1, f"{message[:1].upper()}{message[1:]}.\n")


def parser():
    main = Parser(prog="daily-life")
    main.add_argument("--config", required=True)
    areas = main.add_subparsers(dest="area", required=True)
    steps = areas.add_parser("list").add_subparsers(dest="step", required=True)
    for step in ("add", "remove"):
        steps.add_parser(step).add_argument("entry", nargs="+")
    for step in ("undo", "show"):
        steps.add_parser(step)
    areas.add_parser("today").add_argument("--person")
    steps = areas.add_parser("vote").add_subparsers(dest="step", required=True)
    start = steps.add_parser("start")
    start.add_argument("topic")
    start.add_argument("choice", nargs="+")
    add = steps.add_parser("add")
    add.add_argument("voter")
    add.add_argument("choice", nargs="+")
    for step in ("count", "end"):
        steps.add_parser(step)
    return main


def run_vote(options, settings):
    vote = Vote(settings.state_dir)
    if options.step == "start":
        return vote.start(options.topic, options.choice)
    if options.step == "add":
        return vote.add(options.voter, " ".join(options.choice))
    return vote.count() if options.step == "count" else vote.end()


def run_list(options, shopping):
    if options.step in ("add", "remove"):
        return getattr(shopping, options.step)(" ".join(options.entry))
    return shopping.undo() if options.step == "undo" else shopping.show()


def run(options):
    settings = config.load(options.config)
    if options.area == "vote":
        return run_vote(options, settings)
    cloud = Cloud(config.account(), settings.dav_path)
    shopping = Shopping(settings, cloud)
    if options.area == "list":
        return run_list(options, shopping)
    day = Day(settings, cloud, datetime.now(UTC))
    content = day.shared(shopping) if options.person is None else day.private(options.person)
    return json.dumps(content, ensure_ascii=False, indent=1)


def main(arguments=None):
    options = parser().parse_args(arguments)
    try:
        print(run(options))
    except DailyError as error:
        print(error, file=sys.stderr)
        return 1
    except PermissionError as error:
        print(f"{error.filename} is closed; run this with sudo.", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"A file cannot be used: {error.strerror}; check {error.filename if error.filename else 'the disk'}.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
