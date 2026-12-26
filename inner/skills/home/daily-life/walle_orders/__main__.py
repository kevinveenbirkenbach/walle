import contextlib
import json
import socket
import sys
import time

from daily_life import DailyError, config
from daily_life.dav import Cloud
from daily_life.shopping import Shopping
from daily_life.store import locked
from walle_common import Parser, Trouble, sentence
from walle_guest import guest
from walle_guest.settings import load

from . import MOST_BYTES, Refusal, understand

SECONDS = 5
WINDOW = 600
MOST_THINGS = 5


class Quiet(Shopping):
    @staticmethod
    def doubt(_state, _save):
        return ""


def parser():
    main = Parser(prog="walle-orders")
    main.add_argument("--guest", required=True)
    main.add_argument("--list", required=True)
    return main


def receive(door):
    """
    Args:
        door: the connection; the other side closes its writing side behind the order.

    Returns:
        The bytes that came, cut off a little behind the most an order may have.

    Raises:
        Refusal: the order goes on for too long.
    """
    end, data = time.monotonic() + SECONDS, b""
    while (left := end - time.monotonic()) > 0:
        door.settimeout(left)
        with contextlib.suppress(TimeoutError):
            part = door.recv(MOST_BYTES)
            if not part:
                return data
            data = (data + part)[: MOST_BYTES + 2]
    raise Refusal("The order has no end.")


def count(settings):
    """
    Args:
        settings: the Config of daily-life; the times stand in a file, so a restart forgets nothing.

    Raises:
        Refusal: too many things came in the last minutes.
    """
    with locked(settings.state_dir, "voice", []) as (times, save):
        now = time.time()
        recent = [min(at, now) for at in times if now - at < WINDOW]
        full = len(recent) >= MOST_THINGS
        save(recent if full else [*recent, now])
    if full:
        raise Refusal("Too many things came by voice in ten minutes.")


def shop(path, thing):
    settings = config.load(path)
    shopping = Quiet(settings, Cloud(config.account(), settings.dav_path))
    count(settings)
    try:
        shopping.add(thing)
    except DailyError as error:
        raise Refusal("The shopping list refuses the thing; sudo daily-life list show tells more.") from error


def obey(door, options):
    """
    Args:
        door: the connection with one order.
        options: the paths of both configs.

    Returns:
        The answer.
    """
    try:
        thing = understand(receive(door))
        if thing is None:
            guest.on(load(options.guest))
        else:
            shop(options.list, thing)
    except (Trouble, OSError) as error:
        return {"done": False, "why": sentence(error)}
    return {"done": True}


def serve(door, options):
    answer = obey(door, options)
    door.sendall(f"{json.dumps(answer)}\n".encode())


def main():
    options = parser().parse_args()
    with socket.socket(fileno=sys.stdin.fileno()) as door:
        serve(door, options)


if __name__ == "__main__":
    main()
