import json
import sys
from datetime import UTC, datetime

from walle_common import execute, new_parser

from . import DailyError, config
from .dav import Cloud
from .shopping import Shopping
from .today import Day
from .vote import Vote


def parser():
    main = new_parser("daily-life")
    areas = main.add_subparsers(dest="area", required=True)
    steps = areas.add_parser("list").add_subparsers(dest="step", required=True)
    for step in ("add", "remove"):
        steps.add_parser(step).add_argument("entry", nargs="+")
    for step in ("undo", "show"):
        steps.add_parser(step)
    ways = areas.add_parser("today").add_mutually_exclusive_group()
    ways.add_argument("--person")
    ways.add_argument("--household", action="store_true")
    steps = areas.add_parser("vote").add_subparsers(dest="step", required=True)
    start = steps.add_parser("start")
    start.add_argument("topic")
    start.add_argument("choice", nargs="+")
    for step in ("add", "count", "end"):
        steps.add_parser(step)
    return main


def ballot():
    """
    Returns:
        The voter and the choice, one line each on the standard input.

    Raises:
        DailyError: there are not exactly two lines.
    """
    # Exception: sudo writes every word of a command into its log, so who voted for what never stands there.
    lines = sys.stdin.read().splitlines()
    if len(lines) != 2:
        raise DailyError("The vote needs two lines on its input: the voter and the choice.")
    return lines


def run_vote(options, settings):
    vote = Vote(settings.state_dir)
    if options.step == "start":
        return vote.start(options.topic, options.choice)
    if options.step == "add":
        return vote.add(*ballot())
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
    if options.household:
        return day.household()
    if options.person is not None:
        return day.private(options.person)
    return json.dumps(day.shared(shopping), ensure_ascii=False, indent=1)


def main(arguments=None):
    return execute(parser(), run, arguments)


if __name__ == "__main__":
    sys.exit(main())
