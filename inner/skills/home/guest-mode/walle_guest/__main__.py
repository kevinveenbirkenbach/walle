import sys

from walle_common import execute, new_parser

from . import guest, keeper
from .settings import load


def parser():
    main = new_parser("walle-guest")
    steps = main.add_subparsers(dest="step", required=True)
    steps.add_parser("on")
    off = steps.add_parser("off")
    off.add_argument("--sender", required=True)
    off.add_argument("--code")
    steps.add_parser("status")
    steps.add_parser("keep").add_argument("--once", action="store_true")
    return main


def run(options):
    settings = load(options.config)
    if options.step == "off":
        return guest.off(settings, options.sender, options.code)
    if options.step == "keep":
        return keeper.keep(settings, once=options.once)
    return guest.on(settings) if options.step == "on" else guest.status(settings)


def main(arguments=None):
    return execute(parser(), run, arguments)


if __name__ == "__main__":
    sys.exit(main())
