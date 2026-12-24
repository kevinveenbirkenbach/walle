import sys
from pathlib import Path

from walle_common import execute, new_parser

from . import guest, keeper
from .settings import GuestError, load


def parser():
    main = new_parser("walle-guest")
    steps = main.add_subparsers(dest="step", required=True)
    steps.add_parser("on")
    off = steps.add_parser("off")
    off.add_argument("--sender", required=True)
    off.add_argument("--code")
    steps.add_parser("status")
    keep = steps.add_parser("keep")
    keep.add_argument("--once", action="store_true")
    keep.add_argument("--last", type=Path)
    return main


def usable(options):
    """
    Args:
        options: words of the command line; last names the copy of the settings guest mode began with.

    Returns:
        The Settings, and what is wrong with the config, or None.

    Raises:
        GuestError: the config is broken and there is no copy.
    """
    try:
        return load(options.config), None
    except GuestError as error:
        if options.last is None or not options.last.exists():
            raise
        return load(options.last), f"{str(error).removesuffix('.')}, so the settings from the start of guest mode count"


def run(options):
    if options.step == "keep":
        return keeper.keep(*usable(options), once=options.once)
    settings = load(options.config)
    if options.step == "off":
        return guest.off(settings, options.sender, options.code)
    return guest.on(settings) if options.step == "on" else guest.status(settings)


def main(arguments=None):
    return execute(parser(), run, arguments)


if __name__ == "__main__":
    sys.exit(main())
