import argparse
import re
import subprocess
import sys

SECONDS = 90
ATTACHMENT = re.compile(r"media\s*:", re.IGNORECASE)


class Trouble(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(1, f"{message[:1].upper()}{message[1:]}.\n")


def new_parser(name):
    parser = Parser(prog=name)
    parser.add_argument("--config", action="append", required=True)
    return parser


def sentence(error):
    if isinstance(error, PermissionError):
        return f"{error.filename} is closed; run this with sudo."
    if isinstance(error, OSError):
        return f"A file cannot be used: {error.strerror}; check {error.filename if error.filename else 'the disk'}."
    return str(error)


def execute(parser, run, arguments):
    """
    Args:
        parser: the parser of the program.
        run: takes the options and returns what to print.
        arguments: words of the command line, or None for those of this process.

    Returns:
        The exit code, 0 or 1.
    """
    options = parser.parse_args(arguments)
    # Exception: the command names the config of the administrator first; one more would replace it, and this runs as root.
    if len(options.config) > 1:
        parser.error("give the config once; the command names it already")
    options.config = options.config[0]
    try:
        print(run(options))
    except (Trouble, OSError) as error:
        print(sentence(error), file=sys.stderr)
        return 1
    return 0


def tell(command, chat, text):
    """
    Args:
        command: words of the program that sends; the chat comes behind them, the text into its input.
        chat: where to, as platform:id.
        text: the message.

    Raises:
        Trouble: the message did not go out.
    """
    # Exception: Hermes attaches the file behind "MEDIA:", and a title in a calendar can come from anybody.
    plain = ATTACHMENT.sub("media ", text)
    try:
        done = subprocess.run([*command, chat], input=plain, capture_output=True, text=True, timeout=SECONDS, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Trouble("The chat of walle cannot be reached, so nothing was sent.") from error
    if done.returncode:
        raise Trouble(f"The chat of walle did not take the message (exit code {done.returncode}).")
