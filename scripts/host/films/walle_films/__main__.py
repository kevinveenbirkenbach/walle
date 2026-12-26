import fcntl
import functools
import os
import sys
from pathlib import Path

from walle_films import box, laptop
from walle_films.station import Station, say


def main(words):
    """Args:
        words: the folder in the cloud, the folder for the work.

    Returns:
        The exit code.
    """
    cloud, work = map(Path, words)
    os.umask(0o022)
    work.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (work / "lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            say("another film is being made")
            return 0
        station = Station(cloud, work, functools.partial(laptop.reason_to_wait, work))
        try:
            station.turn()
        except (box.LaptopFailed, OSError) as error:
            say(f"the laptop cannot make films: {error}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
