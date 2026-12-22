import argparse
import sys

from . import guest
from .settings import GuestError, load


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(1, f"{message[:1].upper()}{message[1:]}.\n")


def parser():
    main = Parser(prog="walle-guest")
    main.add_argument("--config", required=True)
    steps = main.add_subparsers(dest="step", required=True)
    steps.add_parser("on")
    steps.add_parser("off").add_argument("--sender", required=True)
    steps.add_parser("status")
    return main


def run(options):
    settings = load(options.config)
    if options.step == "off":
        return guest.off(settings, options.sender)
    return guest.on(settings) if options.step == "on" else guest.status(settings)


def main(arguments=None):
    options = parser().parse_args(arguments)
    try:
        print(run(options))
    except GuestError as error:
        print(error, file=sys.stderr)
        return 1
    except OSError as error:
        print(f"{error.filename} cannot be used: {error.strerror}.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
