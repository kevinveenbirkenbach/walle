import socket
import time
from dataclasses import dataclass

from .problem import NoWay

FRESH = 180
PATIENCE = 5
SOCKS_HELLO = b"\x05\x01\x00"
SOCKS_YES = b"\x05\x00"


@dataclass(frozen=True)
class Way:
    """Args:
        tor: host and port of Tor, or None when the VPN around the box carries everything.
    """

    tor: str | None


def tor_runs(address):
    """Args:
        address: host and port of Tor.

    Returns:
        Whether a proxy answers there.
    """
    host, _, port = address.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), timeout=PATIENCE) as line:
            line.sendall(SOCKS_HELLO)
            return line.recv(2) == SOCKS_YES
    except (OSError, ValueError):
        return False


def vpn_runs(mark):
    """Args:
        mark: the file the Pi touches in the box each minute while the tunnel stands.

    Returns:
        Whether the Pi did so a short time ago.
    """
    try:
        age = time.time() - mark.stat().st_mtime
    except OSError:
        return False
    return 0 <= age < FRESH


def find_way(settings):
    """Args:
        settings: the settings of the wallet.

    Returns:
        How the wallet program reaches its server.
    """
    if settings.tor is not None and tor_runs(settings.tor):
        return Way(settings.tor)
    if vpn_runs(settings.vpn_mark):
        return Way(None)
    raise NoWay("Neither the VPN nor Tor of the household runs, so I asked no server. Nothing was paid.")
