from __future__ import annotations

import os
import signal
import sys
import threading
from collections.abc import Callable

from scripts.household.screen import config as settings
from scripts.household.screen import control as controls


def run(name: str, loop: Callable[[settings.Config, threading.Event], None]) -> int:
    """Args:
        name: what the program is called in its error lines.
        loop: works with the settings until the event is set.

    Returns:
        0 after a stop signal, 1 after an error; systemd starts the program again.
    """
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())
    try:
        loop(settings.from_environment(os.environ), stop)
    except (settings.ConfigError, controls.ControlError, OSError) as error:
        sys.stderr.write(f"walle-screen {name}: {error}\n")
        return 1
    return 0
