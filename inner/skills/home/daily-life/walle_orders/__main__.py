import contextlib
import json
import socket
import sys
import time
from pathlib import Path

from daily_life import DailyError, config
from daily_life.dav import Cloud
from daily_life.shopping import Shopping
from daily_life.store import locked, read, write
from walle_common import Parser, Trouble, sentence
from walle_guest import guest
from walle_guest.settings import load

from . import MOST_BYTES, Refusal, understand

SECONDS = 5
WINDOW = 600
MOST_THINGS = 5
OLDER = "voice.json"
BOOT = Path("/proc/sys/kernel/random/boot_id")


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


def age(entry, boot, since_boot, now):
    """
    Args:
        entry: the boot, the seconds since that boot and the clock's time at which a thing came.
        boot: the boot that runs now.
        since_boot: seconds since it began; setting the clock does not change them.
        now: what the clock says, which counts only for a thing from an earlier boot.

    Returns:
        The seconds since the thing came.
    """
    booted, uptime, wall = entry
    return since_boot - uptime if booted == boot else max(0, now - wall)


def noted(things, times):
    """
    Args:
        things: the entries of this version.
        times: what the clock said at each thing; an older version knows nothing else.

    Returns:
        Every thing once, also one that only the older version counted.
    """
    known = {wall for _boot, _uptime, wall in things}
    return [*things, *(["", 0, wall] for wall in times if wall not in known)]


def count(settings):
    """
    Args:
        settings: the Config of daily-life; the times stand in a file, so a restart forgets nothing, and in a second
            one for an older version, so neither an update nor a step back does.

    Raises:
        Refusal: too many things came in the last minutes.
    """
    with locked(settings.state_dir, "voice-times", []) as (things, save):
        boot, since_boot, now = BOOT.read_text().strip(), time.clock_gettime(time.CLOCK_BOOTTIME), time.time()
        older = Path(settings.state_dir) / OLDER
        aged = (age(entry, boot, since_boot, now) for entry in noted(things, read(older, [])))
        recent = [[boot, since_boot - old, now - old] for old in aged if old < WINDOW]
        full = len(recent) >= MOST_THINGS
        kept = recent if full else [*recent, [boot, since_boot, now]]
        save(kept)
        write(older, [wall for _boot, _uptime, wall in kept])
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
