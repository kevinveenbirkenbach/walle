#!/usr/bin/env python3
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

FRESH_SECONDS = 180
UNKNOWN = "not told"
NETWORK = {
    "ok": "fine",
    "router": "the router does not answer",
    "home": "the router answers but carries nobody at home",
    "outside": "the way to the internet is closed",
    "second machine": "fine, but the second machine does not answer",
}


class FeelError(Exception):
    pass


def load(path, now):
    """Args:
        path: file the watcher of the Pi writes every minute.
        now: present time in UTC.

    Returns:
        Its values.

    Raises:
        FeelError: the file is missing, broken or too old to speak about now.
    """
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
        written = datetime.fromisoformat(values["at"])
        age = (now - written).total_seconds()
    except OSError as error:
        raise FeelError(f"{path}: {error.strerror}") from error
    except (KeyError, TypeError, ValueError) as error:
        raise FeelError(f"{path}: broken, {error}") from error
    if not -FRESH_SECONDS <= age <= FRESH_SECONDS:
        raise FeelError(f"{path}: last written at {values['at']}, too old")
    return values


def told(value, text):
    """Args:
        value: a value of the watcher, None when its sensor said nothing.
        text: how to show it, with {} for the value.

    Returns:
        The text, or UNKNOWN.
    """
    return UNKNOWN if value is None else text.format(value)


def listed(names):
    """Args:
        names: names of services.

    Returns:
        The names in one line, or none.
    """
    return ", ".join(names) if names else "none"


def lines(values):
    """Args:
        values: result of load.

    Returns:
        One line per feeling.
    """
    voltage = {None: UNKNOWN, True: "too low", False: "fine"}[values["low_voltage"]]
    network = NETWORK[values["network"]] if values["network"] else UNKNOWN
    waiting = values["waiting"]
    limits = values["limits"] if "limits" in values else UNKNOWN
    return [
        f"temperature: {told(values['temperature'], '{} degrees')} ({values['step']})",
        f"fan: {told(values['fan'], '{} turns per minute')}",
        f"voltage: {voltage}",
        f"free memory: {told(values['memory_free'], '{} percent')}",
        f"memory limits: {limits}",
        f"disk: {told(values['disk_used'], '{} percent full')}",
        f"disk errors: {told(values['disk_errors'], '{}')}",
        f"ill services: {listed(values['ill'])}",
        f"resting services: {listed(values['resting'])}",
        f"network: {network}",
        f"watcher: {'acts' if values['acts'] else 'only warns'}",
        f"messages of the watcher: {f'{waiting} not sent yet' if waiting else 'all sent'}",
    ]


def main():
    """Returns:
        Exit status: 0 for fresh values, 1 for a failure that was named, 2 for a wrong call.
    """
    if len(sys.argv) != 2:
        print("usage: feel.py <path of selfcare.json>", file=sys.stderr)
        return 2
    try:
        print("\n".join(lines(load(Path(sys.argv[1]), datetime.now(UTC)))))
    except FeelError as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    except KeyError as error:
        print(f"FAIL: {sys.argv[1]}: {error} is missing", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
