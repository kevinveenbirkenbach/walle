import importlib
import json
import sys
import time


def set_clock(ahead, uptime_ahead):
    """Args:
        ahead: seconds the wall clock of the program runs before the real one.
        uptime_ahead: seconds added to the time since the machine started.
    """
    real_time, real_local, real_clock = time.time, time.localtime, time.clock_gettime
    time.time = lambda: real_time() + ahead
    time.localtime = lambda moment=None: real_local(time.time() if moment is None else moment)
    time.clock_gettime = lambda clock: real_clock(clock) + uptime_ahead


def set_constants(folder, constants):
    parts = [part for part in sys.modules.values() if str(getattr(part, "__file__", None)).startswith(folder)]
    for part in parts:
        for name, value in constants.items():
            if hasattr(part, name):
                setattr(part, name, value)


def main(settings, argv):
    sys.path.insert(0, settings["program"])
    cleanup = importlib.import_module("cleanup")
    set_constants(settings["program"], settings["constants"])
    set_clock(settings["ahead"], settings["uptime_ahead"])
    return cleanup.main(argv)


if __name__ == "__main__":
    sys.exit(main(json.loads(sys.argv[1]), sys.argv[2:]))
