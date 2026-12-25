from __future__ import annotations

import contextlib
import logging
import sys
from pathlib import Path

from .document import build
from .server import Server
from .settings import SettingsError, load
from .talk import Service

USAGE = "usage: python -m walle_cozmo.seat.web SETTINGS.json SOCKET"


def main(argv: list[str]) -> int:
    """Args:
        argv: the settings file of the web service, and the local socket of walle_cozmo.

    Returns:
        The exit code.
    """
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    if len(argv) != 2:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        settings = load(Path(argv[0]))
    except SettingsError as error:
        print(error, file=sys.stderr)
        return 1
    with Server(settings, Service(Path(argv[1])), build()) as server:
        address, port = server.server_address[:2]
        logging.getLogger("walle_cozmo.web").info("the page waits on %s port %d", address, port)
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
