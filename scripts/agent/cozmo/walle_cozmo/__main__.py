from __future__ import annotations

import os
import signal
import socket
import stat
import sys
from types import FrameType

from . import post
from .answers import Answer

USAGE = 'walle-cozmo status | look | say "<text>" | sound | face <name> | drive <mm> | turn <degrees> | go-home | stop'
SOCKET = "/run/walle-cozmo/orders.sock"
MEMORY = "/dev/shm"  # nocheck: security.temp-path -- a picture may only go into memory
SECONDS = 600.0
STOP_SECONDS = 5.0


def _in_memory(out: int) -> bool:
    there = os.fstat(out)
    return stat.S_ISREG(there.st_mode) and there.st_dev == os.stat(MEMORY).st_dev


class _Interrupted(Exception):
    pass


def _interrupt(*_: int | FrameType | None) -> None:
    raise _Interrupted


def ask(path: str, command: str, argument: str, seconds: float) -> Answer:
    """Args:
        path: the socket of the service.
        command: what Cozmo shall do.
        argument: what belongs to it, or an empty text.
        seconds: how long to wait for the answer.

    Returns:
        The answer of the service.
    """
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(seconds)
            connection.connect(path)
            post.send_order(connection, command, argument)
            return post.read_answer(connection)
    except (OSError, ValueError, KeyError, TypeError):
        return Answer(False, f"The service behind {path} does not answer. Check: systemctl status walle-cozmo")


def main(argv: list[str], path: str) -> int:
    """Args:
        argv: the order and what belongs to it.
        path: the socket of the service.

    Returns:
        0 when Cozmo did it, 1 when not.
    """
    if not argv or len(argv) > 2:
        sys.stderr.write(f"Usage: {USAGE}\n")
        return 1
    command, argument = argv[0], "".join(argv[1:])
    if command == "look" and not _in_memory(sys.stdout.fileno()):
        sys.stderr.write(f"look needs a file in memory: umask 077; walle-cozmo look > {MEMORY}/cozmo.jpg\n")
        return 1
    signal.signal(signal.SIGTERM, _interrupt)
    signal.signal(signal.SIGINT, _interrupt)
    try:
        answer = ask(path, command, argument, SECONDS)
    except _Interrupted:
        answer = Answer(False, "The order was broken off. " + ask(path, "stop", "", STOP_SECONDS).sentence)
    out = sys.stdout
    if command == "look":
        sys.stdout.buffer.write(answer.picture)
        out = sys.stderr
    out.write(answer.sentence + "\n")
    return 0 if answer.ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], SOCKET))
