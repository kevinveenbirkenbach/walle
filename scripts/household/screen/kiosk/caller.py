from __future__ import annotations

import socket
import sys
from pathlib import Path

TABLE = Path("/proc/net/tcp")
OWNER_FIELD = 7


def _end(host: str, port: int) -> str:
    return f"{int.from_bytes(socket.inet_aton(host), sys.byteorder):08X}:{port:04X}"


def uid(peer: tuple[str, int], host: str, port: int) -> int | None:
    """Args:
        peer: address and port a connection to the page server comes from.
        host: the address the page server listens on.
        port: the port the page server listens on.

    Returns:
        The user who owns the caller's end of that connection, as the kernel's socket table tells it. None when the table cannot be read or holds no such connection.
    """
    try:
        caller, served = _end(peer[0], peer[1]), _end(host, port)
        lines = TABLE.read_text(encoding="ascii").splitlines()
    except (OSError, ValueError):
        return None
    for line in lines:
        fields = line.split()
        if len(fields) > OWNER_FIELD and fields[1] == caller and fields[2] == served and fields[OWNER_FIELD].isdigit():
            return int(fields[OWNER_FIELD])
    return None
