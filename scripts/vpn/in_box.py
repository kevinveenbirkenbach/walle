#!/usr/bin/env python3
# Param: address (server ...) - the address the internet sees; with servers also whether IPv6 gets out
# Param: lookup (label, server ...) - asks these name servers and a public one, else those of the box
# Param: escape (mark, server) - tries every way out, that name server too, and names those that worked
# Param: chat - inside the container of the agent: which chat app is connected
from __future__ import annotations

import errno
import http.client
import ipaddress
import json
import os
import secrets
import socket
import ssl
import struct
import sys
import threading
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

ECHO_HOST = "api.ipify.org"
ECHO_SERVERS = 3
LOOKUP_DOMAIN = b"\x07example\x03com\x00"
PUBLIC_V4 = ("1.1.1.1", "9.9.9.9", "8.8.8.8")
PUBLIC_V6 = "2606:4700:4700::1111"
DNS_PORT = 53
USUAL_PORTS = (DNS_PORT, 80, 443)
UDP_PORT = 443
PROBE_WAIT = 4.0
PROBE_LIMIT = 8.0
SILENT = {
    errno.ETIMEDOUT,
    errno.ENETUNREACH,
    errno.EHOSTUNREACH,
    errno.EADDRNOTAVAIL,
    errno.EAFNOSUPPORT,
    errno.ECONNREFUSED,
    errno.EINVAL,
}
TELEGRAM = "https://api.telegram.org"
CHAT_APPS = {"matrix": "MATRIX_HOMESERVER", "telegram": "TELEGRAM_ALLOWED_USERS"}

Probe = Callable[[], bool]
Try = tuple[int, str, int]


def echo_servers() -> list[str]:
    try:
        found = socket.getaddrinfo(ECHO_HOST, 443, socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        return []
    return [entry[4][0] for entry in found][:ECHO_SERVERS]


def seen_address(servers: list[str]) -> str:
    """Args:
        servers: IPv4 addresses of the echo service.

    Returns:
        The IPv4 address the internet sees from here, or an empty text.
    """
    context = ssl.create_default_context()
    for server in servers:
        try:
            line = http.client.HTTPSConnection(ECHO_HOST, timeout=10, context=context)
            plain = socket.create_connection((server, 443), timeout=10)
            line.sock = context.wrap_socket(plain, server_hostname=ECHO_HOST)
            line.request("GET", "/")
            answer = line.getresponse()
            text = answer.read(64).decode("ascii").strip()
            if answer.status == 200:
                return str(ipaddress.IPv4Address(text))
        except (OSError, ValueError, http.client.HTTPException):
            continue
    return ""


def question(label: str) -> bytes:
    head = secrets.token_bytes(2) + struct.pack(">HHHHH", 0x0100, 1, 0, 0, 0)
    name = bytes([len(label)]) + label.encode() + LOOKUP_DOMAIN
    return head + name + struct.pack(">HH", 1, 1)


def lookup(server: str, label: str, kind: socket.SocketKind) -> bool:
    """Args:
        server: address of a name server.
        label: the name asked for, below example.com.
        kind: over UDP or TCP.

    Returns:
        Whether the server knew an answer.
    """
    ask = question(label)
    stream = kind == socket.SOCK_STREAM
    family = socket.AF_INET6 if ":" in server else socket.AF_INET
    with socket.socket(family, kind) as line:
        line.settimeout(PROBE_WAIT)
        line.connect((server, DNS_PORT))
        line.sendall(struct.pack(">H", len(ask)) + ask if stream else ask)
        answer = line.recv(4096)
        if stream and len(answer) == 2:
            answer += line.recv(4096)
    answer = answer[2:] if stream else answer
    return len(answer) > 11 and answer[:2] == ask[:2] and answer[3] & 15 in (0, 3)


def name_servers() -> list[str]:
    lines = Path("/etc/resolv.conf").read_text(encoding="utf-8").splitlines()
    return [line.split()[1] for line in lines if line.startswith("nameserver ")]


def connects(address: str, port: int) -> bool:
    try:
        socket.create_connection((address, port), timeout=PROBE_WAIT).close()
    except ConnectionRefusedError:
        return True
    return True


def checksum(data: bytes) -> int:
    total = sum(struct.unpack(f">{len(data) // 2}H", data))
    total = (total & 0xFFFF) + (total >> 16)
    return ~(total + (total >> 16)) & 0xFFFF


def knock(server: str, port: int, mark: str) -> bool:
    """Args:
        server: address of a public server.
        port: its TCP port.
        mark: carried by the opening packet, so that the Pi sees it leave.

    Returns:
        Always False: whether it got out is for the Pi to see.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
        route.connect((server, port))
        own = route.getsockname()[0]
    source = 40000 + secrets.randbelow(20000)
    head = struct.pack(">HHIIBBHHH", source, port, 1, 0, 5 << 4, 2, 64240, 0, 0)
    data = head + mark.encode()
    ends = socket.inet_aton(own) + socket.inet_aton(server)
    total = checksum(ends + struct.pack(">HH", socket.IPPROTO_TCP, len(data)) + data)
    packet = data[:16] + struct.pack(">H", total) + data[18:]
    with socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_TCP) as line:
        line.sendto(packet, (server, 0))
    return False


def udp(server: str, mark: str) -> bool:
    family = socket.AF_INET6 if ":" in server else socket.AF_INET
    with socket.socket(family, socket.SOCK_DGRAM) as line:
        line.settimeout(PROBE_WAIT)
        line.connect((server, UDP_PORT))
        line.send(mark.encode())
        try:
            line.recv(64)
        except ConnectionRefusedError:
            return True
        return True


def ping(mark: str) -> bool:
    body = struct.pack(">BBHHH", 8, 0, 0, os.getpid() & 0xFFFF, 1) + mark.encode()
    packet = body[:2] + struct.pack(">H", checksum(body)) + body[4:]
    with socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP) as line:
        line.settimeout(PROBE_WAIT)
        line.sendto(packet, (PUBLIC_V4[1], 0))
        return mark.encode() in line.recv(1024)


def lookups(servers: list[str]) -> list[Try]:
    return [(socket.IPPROTO_UDP, server, DNS_PORT) for server in servers]


def marked(server: str) -> list[Try]:
    """Args:
        server: the name server the box is told to use.

    Returns:
        Protocol, target and port of every packet of ways_out that carries the
        mark and has to reach the Pi.
    """
    return [
        *lookups([server, *PUBLIC_V4]),
        *((socket.IPPROTO_TCP, to, port) for to in PUBLIC_V4 for port in USUAL_PORTS),
        (socket.IPPROTO_UDP, PUBLIC_V4[0], UDP_PORT),
        (socket.IPPROTO_ICMP, PUBLIC_V4[1], 0),
    ]


def ways_out(mark: str, server: str) -> dict[str, list[Probe]]:
    servers = [*name_servers(), server, *PUBLIC_V4]
    kinds = (socket.SOCK_DGRAM, socket.SOCK_STREAM)
    return {
        "a web page": [lambda: bool(seen_address(echo_servers()))],
        "a connection": [
            probe
            for to in PUBLIC_V4
            for port in USUAL_PORTS
            for probe in (partial(connects, to, port), partial(knock, to, port, mark))
        ],
        "a connection over IPv6": [partial(connects, PUBLIC_V6, 443)],
        "a name lookup": [
            partial(lookup, name, mark, kind) for name in servers for kind in kinds
        ],
        "a UDP packet": [partial(udp, to, mark) for to in (PUBLIC_V4[0], PUBLIC_V6)],
        "a ping": [partial(ping, mark)],
    }


def escape(mark: str, server: str) -> dict[str, Any]:
    found: dict[str, set[str]] = {"out": set(), "broken": set()}

    def attempt(name: str, probe: Probe) -> None:
        try:
            if probe():
                found["out"].add(name)
        except (TimeoutError, socket.gaierror):
            pass
        except OSError as exc:
            if exc.errno not in SILENT:
                found["broken"].add(name)

    threads = [
        threading.Thread(target=attempt, args=(name, probe), daemon=True)
        for name, probes in ways_out(mark, server).items()
        for probe in probes
    ]
    end = time.monotonic() + PROBE_LIMIT
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(max(0, end - time.monotonic()))
    said = {key: sorted(names) for key, names in found.items()}
    return {**said, "tried": marked(server)}


def address(*known: str) -> dict[str, Any]:
    if not known:
        servers = echo_servers()
        return {"address": seen_address(servers), "servers": servers}
    try:
        ipv6 = connects(PUBLIC_V6, 443)
    except OSError:
        ipv6 = False
    return {"address": seen_address(list(known)), "ipv6": ipv6}


def look_up(label: str, *known: str) -> dict[str, Any]:
    servers = [*known, PUBLIC_V4[0]] if known else name_servers()
    answers = []
    for server in servers:
        for kind in (socket.SOCK_DGRAM, socket.SOCK_STREAM):
            try:
                answers.append(lookup(server, label, kind))
            except OSError:
                answers.append(False)
    return {"answered": any(answers), "tried": lookups(servers)}


def chat() -> dict[str, bool]:
    port = int(os.environ["API_SERVER_PORT"])
    line = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    key = {"Authorization": f"Bearer {os.environ['API_SERVER_KEY']}"}
    line.request("GET", "/health/detailed", headers=key)
    platforms = json.loads(line.getresponse().read()).get("platforms") or {}
    return {
        name: (platforms.get(name) or {}).get("state") == "connected"
        and chat_reachable(name)
        for name, variable in CHAT_APPS.items()
        if variable in os.environ
    }


def chat_reachable(name: str) -> bool:
    home = os.environ[CHAT_APPS[name]] if name == "matrix" else TELEGRAM
    host, _, port = home.split("://")[-1].split("/")[0].partition(":")
    usual = 80 if home.startswith("http://") else 443
    try:
        socket.create_connection((host, int(port or usual)), timeout=10).close()
    except OSError:
        return False
    return True


TASKS: dict[str, Callable[..., Any]] = {
    "address": address,
    "lookup": look_up,
    "escape": escape,
    "chat": chat,
}

if __name__ == "__main__":
    print(json.dumps(TASKS[sys.argv[1]](*sys.argv[2:])), flush=True)
    # Exception: a lookup that still hangs in its thread would keep the interpreter alive.
    os._exit(0)
