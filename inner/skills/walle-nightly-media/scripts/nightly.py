#!/usr/bin/env python3
import argparse
import sys
from datetime import datetime, timezone

from failure import Failure
from name_list import read_names
from render import render
from results import check, write_manifest
from run_folder import (
    PICTURE,
    SOUND,
    TEXT,
    VIDEO,
    clear,
    completed_day,
    create,
    discard,
    load,
    product,
    read_file,
)
from text_check import check_private, check_text


class Parser(argparse.ArgumentParser):
    def error(self, message):
        """Args:
            message: what is wrong with the arguments.

        Raises:
            Failure: always.
        """
        raise Failure(f"The arguments of {self.prog} are wrong: {message}.")


def start(options):
    now = datetime.now(timezone.utc)
    day = completed_day(options.date, now)
    read_names(options.names)
    run = create(options.run, day, now)
    return f"The run for {run.day} is open in {run.folder}."


def prompt(options):
    check_private(options.prompt, "prompt", read_names(options.names))
    return "The prompt holds nothing private."


def text(options):
    run = load(options.run)
    discard(run, [TEXT, SOUND, PICTURE, VIDEO])
    names = read_names(options.names)
    words = (options.min_words, options.max_words)
    path, count = check_text(run, read_file(options.draft), names, words)
    sound = product(run, SOUND)
    return f"The text with {count} words is fine: speak {path} into {sound}."


def picture_and_video(options):
    limits = (options.min_seconds, options.max_seconds)
    path = render(load(options.run), options.template, options.scene, limits)
    return f"The video is ready: {path}."


def check_results(options):
    limits = (options.min_seconds, options.max_seconds)
    names = read_names(options.names)
    sound, video = check(load(options.run), names, limits)
    return f"The sound has {sound:.3f} and the video {video:.3f} seconds, all fine."


def manifest(options):
    limits = (options.min_seconds, options.max_seconds)
    names = read_names(options.names)
    path = write_manifest(load(options.run), names, limits)
    return f"The manifest is ready: {path}."


def clear_run(options):
    return f"The run in {clear(options.run)} is removed."


LIMITS = {"min-seconds": float, "max-seconds": float}


COMMANDS = {
    "start": (start, {"date": str, "names": str, "run": str}),
    "prompt": (prompt, {"names": str, "prompt": str}),
    "text": (
        text,
        {"run": str, "names": str, "draft": str, "min-words": int, "max-words": int},
    ),
    "render": (
        picture_and_video,
        {"run": str, "template": str, "scene": str, **LIMITS},
    ),
    "check": (check_results, {"run": str, "names": str, **LIMITS}),
    "manifest": (manifest, {"run": str, "names": str, **LIMITS}),
    "clear": (clear_run, {"run": str}),
}


def parse(arguments):
    """Args:
        arguments: the command line without the program name.

    Returns:
        The parsed options with the step to run.

    Raises:
        Failure: an argument is missing, unknown or wrong.
    """
    parser = Parser(prog="nightly", allow_abbrev=False)
    steps = parser.add_subparsers(dest="step", required=True)
    for name, (step, options) in COMMANDS.items():
        command = steps.add_parser(name, allow_abbrev=False)
        command.set_defaults(run_step=step)
        for option, kind in options.items():
            command.add_argument(f"--{option}", type=kind, required=True)
    return parser.parse_args(arguments)


def main(arguments):
    """Args:
        arguments: the command line without the program name.

    Returns:
        0 when the step worked, else 1.
    """
    try:
        options = parse(arguments)
        print(options.run_step(options))
    except Failure as failure:
        print(failure, file=sys.stderr)
        return 1
    except OSError as error:
        print(f"The step stopped: {error}.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
