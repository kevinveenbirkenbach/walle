import argparse
import sys

from . import guest
from .settings import GuestError, load


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(1, f"{message[:1].upper()}{message[1:]}.\n")


def parser():
    main = Parser(prog="walle-guest")
    main.add_argument("--config", action="append", required=True)
    steps = main.add_subparsers(dest="step", required=True)
    steps.add_parser("on")
    steps.add_parser("off").add_argument("--sender", required=True)
    steps.add_parser("status")
    return main


def run(options):
    settings = load(options.config[0])
    if options.step == "off":
        return guest.off(settings, options.sender)
    return guest.on(settings) if options.step == "on" else guest.status(settings)


def sentence(error):
    if isinstance(error, PermissionError):
        return f"{error.filename} is closed; run this with sudo."
    if isinstance(error, OSError):
        return f"A file cannot be used: {error.strerror}; check {error.filename if error.filename else 'the disk'}."
    return str(error)


def main(arguments=None):
    words = parser()
    options = words.parse_args(arguments)
    if len(options.config) > 1:
        words.error("give the config once; walle-guest names it already")
    try:
        print(run(options))
    except (GuestError, OSError) as error:
        print(sentence(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
