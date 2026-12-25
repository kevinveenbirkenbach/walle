from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from pathlib import Path

from ...settings import SettingsError, check, port, read_file

HOST = re.compile(r"[a-z0-9.-]+(:[0-9]{1,5})?|\[[0-9a-f:]+\](:[0-9]{1,5})?")


@dataclass(frozen=True)
class WebSettings:
    address: str
    port: int
    hosts: frozenset[str]


def _address(value: object) -> str:
    try:
        address = ipaddress.ip_address(value if isinstance(value, str) else "")
    except ValueError as error:
        raise SettingsError(f"{value!r} is no address such as 127.0.0.1") from error
    if not address.is_loopback:
        raise SettingsError(
            f"{value} can be reached from the network, and this service has no login; write 127.0.0.1 and put a web "
            "server with a login in front of it"
        )
    return str(address)


def _hosts(value: object) -> frozenset[str]:
    if not isinstance(value, list) or not value:
        raise SettingsError("name every host the page is opened under, such as cozmo.example.org")
    for host in value:
        if not isinstance(host, str) or not HOST.fullmatch(host):
            raise SettingsError(f"{host!r} is no host name in small letters, with or without a port")
    return frozenset(value)


READERS = {"address": _address, "port": port, "hosts": _hosts}


def parse(data: object, source: str) -> WebSettings:
    """Args:
        data: the loaded settings of the web service.
        source: where they come from, for the error text.

    Returns:
        The checked settings.

    Raises:
        SettingsError: a key is missing, unknown or has a wrong value; the text names it.
    """
    return WebSettings(**check(data, source, READERS))


def load(path: Path) -> WebSettings:
    """Args:
        path: the settings file of the web service.

    Returns:
        The checked settings.

    Raises:
        SettingsError: the file is missing or wrong; the text names it.
    """
    return parse(read_file(path), str(path))
