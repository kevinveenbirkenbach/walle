from __future__ import annotations

import ipaddress
import os
import re
import stat
from dataclasses import dataclass, field

SIZE_LIMIT = 64 * 1024
KEY = re.compile(r"[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=")
HEADER = re.compile(r"\[\s*(\w+)\s*\]")
HOST_NAME = re.compile(
    r"(?=.{1,253}\Z)[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?"
    r"(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)*"
)
EVERYTHING = [ipaddress.ip_network("0.0.0.0/0")]
NOT_WIREGUARD = (
    "is not a WireGuard file; download the WireGuard configuration of one server, "
    "a text file that ends in .conf, and unpack it first when it is an archive"
)

Section = dict[str, list[str]]


class Refusal(Exception):
    pass


@dataclass(frozen=True)
class Profile:
    address: str
    dns: list[str]
    public_key: str
    host: str
    port: int
    private_key: str = field(repr=False)
    preshared_key: str = field(repr=False)


def _close(handle: int, path: str) -> bool:
    mode = stat.S_IMODE(os.fstat(handle).st_mode)
    if not mode & 0o077:
        return False
    refusal = Refusal(
        f"{path} can be read by other users and cannot be closed; "
        "copy it into your home folder and use the copy"
    )
    try:
        os.fchmod(handle, mode & 0o700)
    except OSError:
        raise refusal from None
    if os.fstat(handle).st_mode & 0o077:
        raise refusal
    return True


def read_closed(path: str) -> tuple[str, bool]:
    """Args:
        path: the downloaded file.

    Returns:
        The text, and whether other users could read the file until now.

    Raises:
        Refusal: the file is missing, no plain text file or cannot be closed.
    """
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        raise Refusal(f"{path} does not exist") from None
    except OSError as exc:
        raise Refusal(f"{path} cannot be opened: {exc.strerror}") from None
    if not stat.S_ISREG(os.fstat(handle).st_mode):
        os.close(handle)
        raise Refusal(f"{path} is no file")
    with os.fdopen(handle, "rb") as source:
        was_open = _close(handle, path)
        data = source.read(SIZE_LIMIT + 1)
    if len(data) > SIZE_LIMIT:
        raise Refusal(f"{path} {NOT_WIREGUARD}")
    try:
        return data.decode("utf-8-sig"), was_open
    except UnicodeDecodeError:
        raise Refusal(f"{path} {NOT_WIREGUARD}") from None


def _sections(text: str) -> list[tuple[str, Section]]:
    found: list[tuple[str, Section]] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        header = HEADER.fullmatch(line)
        if header:
            found.append((header.group(1).lower(), {}))
            continue
        name, equals, value = line.partition("=")
        if not equals or not found:
            raise Refusal(NOT_WIREGUARD)
        found[-1][1].setdefault(name.strip().lower(), []).append(value.strip())
    return found


def _one(section: Section, name: str, label: str) -> str:
    values = section.get(name, [])
    if len(values) > 1:
        raise Refusal(f"names {label} more than once; download it again")
    return values[0] if values else ""


def _listed(section: Section, name: str) -> list[str]:
    parts = ",".join(section.get(name, [])).split(",")
    return [part.strip() for part in parts if part.strip()]


def _key(section: Section, name: str, label: str, missing: str) -> str:
    value = _one(section, name, label)
    if not value and missing:
        raise Refusal(missing)
    if value and not KEY.fullmatch(value):
        raise Refusal(f"holds a damaged {label}; download it again")
    return value


def _ipv4(values: list[str], label: str) -> list[ipaddress.IPv4Interface]:
    found = []
    for value in values:
        try:
            interface = ipaddress.ip_interface(value)
        except ValueError:
            raise Refusal(
                f"holds a damaged entry in {label}; download it again"
            ) from None
        if interface.version == 4:
            found.append(interface)
    return found


def _resolvers(section: Section) -> list[str]:
    literal = [v for v in _listed(section, "dns") if re.fullmatch(r"[0-9.]+|.*:.*", v)]
    return [str(entry.ip) for entry in _ipv4(literal, "DNS")]


def _endpoint(section: Section) -> tuple[str, int]:
    value = _one(section, "endpoint", "the server address")
    if value.startswith("["):
        raise Refusal(
            "reaches its server over IPv6 only, and the tunnel needs IPv4; "
            "download it again with an IPv4 server address"
        )
    host, _, port = value.rpartition(":")
    numeric = re.fullmatch(r"[0-9.]+", host)
    valid = HOST_NAME.fullmatch(host) and re.fullmatch(r"[0-9]{1,5}", port)
    if not valid or (numeric and not _ipv4([host], "Endpoint")):
        raise Refusal("names no usable server address; download it again")
    if not 0 < int(port) < 65536:
        raise Refusal("names no usable server port; download it again")
    return host, int(port)


def _parts(text: str) -> tuple[Section, Section]:
    sections = _sections(text)
    interfaces = [body for name, body in sections if name == "interface"]
    peers = [body for name, body in sections if name == "peer"]
    if len(interfaces) != 1 or len(interfaces) + len(peers) != len(sections):
        raise Refusal(NOT_WIREGUARD)
    if len(peers) != 1:
        raise Refusal(
            f"names {len(peers)} servers instead of one; "
            "download it again with exactly one server"
        )
    return interfaces[0], peers[0]


def parse(text: str) -> Profile:
    """Args:
        text: the content of a WireGuard configuration.

    Returns:
        What core's networks.provider needs, reduced to IPv4.

    Raises:
        Refusal: the file cannot carry the box; the message holds no value of it.
    """
    interface, peer = _parts(text)
    private_key = _key(
        interface,
        "privatekey",
        "private key",
        "holds no private key; download it again and let the provider create the key",
    )
    public_key = _key(
        peer, "publickey", "server key", "holds no server key; download it again"
    )
    addresses = _ipv4(_listed(interface, "address"), "Address")
    if len(addresses) != 1:
        raise Refusal(
            f"holds {len(addresses)} IPv4 addresses instead of one, and the tunnel "
            "carries IPv4 only; download it again with IPv4"
        )
    routed = [e.network for e in _ipv4(_listed(peer, "allowedips"), "AllowedIPs")]
    if list(ipaddress.collapse_addresses(routed)) != EVERYTHING:
        raise Refusal(
            "sends only a part of the internet (IPv4) through the tunnel; "
            "download it again for all traffic"
        )
    dns = _resolvers(interface)
    if not dns:
        raise Refusal("names no DNS server with an IPv4 address; download it again")
    host, port = _endpoint(peer)
    return Profile(
        address=f"{addresses[0].ip}/32",
        dns=dns,
        public_key=public_key,
        host=host,
        port=port,
        private_key=private_key,
        preshared_key=_key(peer, "presharedkey", "preshared key", ""),
    )
