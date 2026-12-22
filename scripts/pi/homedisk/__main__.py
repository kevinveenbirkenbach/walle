import os
import signal
import sys

from . import home
from .adopt import adopt
from .host import RefusedError, lock
from .look import look
from .prepare import prepare

USAGE = "usage: <instance> <project> look | prepare <serial> | adopt <serial>"
CHANGES = {"prepare": prepare, "adopt": adopt}
STOPS = (signal.SIGINT, signal.SIGHUP, signal.SIGTERM)


def stop(_number, _frame):
    """
    Raises:
        KeyboardInterrupt: always; a second signal must not stop the closing.
    """
    for number in STOPS:
        signal.signal(number, signal.SIG_IGN)
    raise KeyboardInterrupt


def command(arguments):
    """
    Args:
        arguments: instance, project, action and the serial of a change.

    Raises:
        RefusedError: the arguments, the terminal or the disk do not allow it.
    """
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise RefusedError("this needs a terminal, because it asks its owner")
    if os.geteuid() != 0 or "SUDO_USER" not in os.environ:
        raise RefusedError("run it through make, which starts it with sudo")
    if len(arguments) == 3 and arguments[2] == "look":
        look()
        return
    if len(arguments) != 4 or arguments[2] not in CHANGES:
        raise RefusedError(USAGE)
    box, project, action, serial = arguments
    home.refuse_unready()
    owner = home.box_root(box, project)
    CHANGES[action](serial.strip(), owner, os.environ["SUDO_USER"])


def main():
    """
    Returns:
        0 when the command finished, else 1.
    """
    for number in STOPS:
        signal.signal(number, stop)
    try:
        with lock():
            command(sys.argv[1:])
    except (RefusedError, OSError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nFAIL: stopped", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
