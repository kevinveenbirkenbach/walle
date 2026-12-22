#!/usr/bin/env python3
# Param: $1 - phase: look, stop, chat or restore
# Param: $2 - Incus instance of the box
# Param: $3 - Incus project of that instance
# Param: $4 - bridge the box hangs on
# Param: $5 - in_box.py as base64, run in the network of the box and inside it
from __future__ import annotations

import base64
import contextlib
import ipaddress
import json
import secrets
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TUNNEL = "wg-provider"
UNIT = f"wg-quick@{TUNNEL}.service"
TIMER = "walle-vpn-check"
STOP_LIMIT = 60
HANDSHAKE_LIMIT = 180
CHAT_LIMIT = 120
CHAT_PAUSE = 3
INTERFACES = Path("/sys/class/net")
CONFIG = Path(f"/etc/wireguard/{TUNNEL}.conf")
ANSWER_LIMIT = 65536
WAYS_OUT = (
    "a web page",
    "a connection",
    "a connection over IPv6",
    "a name lookup",
    "a UDP packet",
    "a ping",
)
EVERY_KIND = {socket.IPPROTO_ICMP, socket.IPPROTO_TCP, socket.IPPROTO_UDP}
CHAT_APPS = ("matrix", "telegram")
AGENT = ("docker", "exec", "-i", "hermes")


class Interrupted(Exception):
    pass


def answer(command: list[str], program: bytes, limit: float) -> Any:
    """Args:
        command: a Python that reads its program from stdin, and its arguments.
        program: in_box.py.
        limit: seconds.

    Returns:
        What the task answered, or None when it did not run through, took too
        long or said too much.
    """
    pipes = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE}
    try:
        with subprocess.Popen(command, stderr=subprocess.DEVNULL, **pipes) as child:
            clock = threading.Timer(limit, child.kill)
            clock.start()
            try:
                child.stdin.write(program)
                child.stdin.close()
                text = child.stdout.read(ANSWER_LIMIT + 1)
                if len(text) > ANSWER_LIMIT or child.wait():
                    return None
                return json.loads(text)
            finally:
                child.kill()
                clock.cancel()
    except (OSError, RecursionError, ValueError):
        return None


@dataclass(frozen=True)
class Box:
    instance: str
    project: str
    bridge: str
    program: bytes

    def send(self, *args: str, limit: float) -> Any:
        """
        Args:
            args: task of in_box.py and its arguments; the Python of the Pi
                runs it in the network of the box, out of reach of the box.
            limit: seconds.

        Returns:
            What the task answered, or None when it did not run through.
        """
        source = f"/1.0/instances/{self.instance}/state?project={self.project}"
        state = answer(["incus", "query", source], b"", 20)
        pid = state.get("pid") if isinstance(state, dict) else None
        if type(pid) is not int or pid < 2:
            return None
        enter = ["nsenter", f"--net=/proc/{pid}/ns/net"]
        return answer([*enter, "python3", "-", *args], self.program, limit)

    def ask(self, *args: str, limit: float, enter: tuple[str, ...] = ()) -> Any:
        """Args:
            args: task of in_box.py and its arguments; the box runs it itself.
            limit: seconds.
            enter: command that leads further inside the box.

        Returns:
            What the task answered, or None when it did not run through.
        """
        command = ["incus", "exec", self.instance, "--project", self.project, "--"]
        command += [*enter, "python3", "-", *args]
        return answer(command, self.program, limit)

    def interfaces(self) -> set[str]:
        """
        Returns:
            The bridge and its members, where a packet has not left the box yet.
        """
        members = INTERFACES / self.bridge / "brif"
        return {self.bridge, *(entry.name for entry in members.iterdir())}


def say(line: str, good: bool, detail: str) -> None:
    # Exception: after a cut connection nobody reads this any more, and the tunnel still has to start again.
    with contextlib.suppress(BrokenPipeError):
        print(f"VPN-CHECK|{line}|{'yes' if good else 'no'}|{detail}", flush=True)


def run(*command: str) -> bool:
    return not subprocess.run(command, capture_output=True, check=False).returncode


def bound_for_internet(packet: bytes) -> set[int]:
    """
    Args:
        packet: starts with its IP header.

    Returns:
        The protocol number of an IPv4 packet that a router would pass on to
        the internet, else nothing.
    """
    if packet[0] >> 4 != 4 or packet[8] < 2:
        return set()
    public = ipaddress.IPv4Address(packet[16:20]).is_global
    return {packet[9]} if public else set()


class Watch:
    """
    Args:
        marks: texts looked for in every packet of every interface.
    """

    def __init__(self, *marks: str):
        self.marks = [mark.encode() for mark in marks]
        self.seen: set[str] = set()
        self.sent: set[int] = set()
        self.lost = False
        self.done = threading.Event()
        self.reader = threading.Thread(target=self._read, daemon=True)

    def __enter__(self) -> Watch:
        everything = socket.htons(0x0003)
        self.tap = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, everything)
        self.tap.setsockopt(socket.SOL_SOCKET, 33, 64 << 20)
        self.tap.settimeout(0.2)
        self.reader.start()
        return self

    def _read(self) -> None:
        while not self.done.is_set():
            try:
                data, origin = self.tap.recvfrom(65535)
            except TimeoutError:
                continue
            text = data.lower()
            if any(mark in text for mark in self.marks):
                self.seen.add(origin[0])
                self.sent |= bound_for_internet(data)

    def __exit__(self, *_exc: object) -> None:
        time.sleep(0.5)
        self.done.set()
        self.reader.join()
        self.lost = struct.unpack("II", self.tap.getsockopt(263, 6, 8))[1] > 0
        self.tap.close()


def tunnel_exists() -> bool:
    return (INTERFACES / TUNNEL).exists()


def handshake_fresh() -> bool:
    shown = subprocess.run(
        ["wg", "show", TUNNEL, "latest-handshakes"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split()
    return len(shown) == 2 and time.time() - int(shown[1]) < HANDSHAKE_LIMIT


def address_in(said: Any) -> ipaddress.IPv4Address | None:
    try:
        return ipaddress.IPv4Address(said["address"])
    except (KeyError, TypeError, ValueError):
        return None


def why_not_hidden(home: Any, seen: Any) -> str:
    """Args:
        home: what the Pi learned about its own address.
        seen: what the Pi learned in the network of the box.

    Returns:
        Why the flat may still be visible, or an empty text.
    """
    here, there = address_in(home), address_in(seen)
    said = seen if isinstance(seen, dict) else {}
    reasons = (
        (here is None, "the Pi could not ask the internet for its own address"),
        (not said, "the box does not run"),
        (
            said.get("ipv6") is not False,
            "the box reaches the internet over IPv6, past the tunnel",
        ),
        (here == there, "the box shows the address of your flat"),
        (not tunnel_exists(), "the tunnel is not running"),
        (
            not handshake_fresh(),
            "the provider does not answer; is the plan still paid?",
        ),
        (there is None, "the tunnel is up, but the box gets nothing through it"),
    )
    return next((why for wrong, why in reasons if wrong), "")


def look_at_address(box: Box) -> None:
    home = answer(["python3", "-", "address"], box.program, 60)
    servers = home["servers"] if address_in(home) else []
    why = why_not_hidden(home, box.send("address", *servers, limit=60))
    say("1", not why, why)


def look_at_lookups(box: Box) -> None:
    label = secrets.token_hex(12)
    with Watch(label) as watch:
        answered = box.ask("lookup", label, limit=60)
    leaks = watch.seen - box.interfaces() - {TUNNEL}
    if answered is None:
        say("2", False, "the box did not answer")
    elif leaks:
        say("2", False, "a lookup left past the tunnel")
    elif watch.lost:
        say("2", False, "too much traffic to be sure; run the check again")
    elif TUNNEL not in watch.seen:
        say("2", False, "no lookup went into the tunnel")
    else:
        good = answered is True
        say("2", good, "" if good else "the lookup got no answer")


def restore(last: bool) -> None:
    """
    Args:
        last: whether no other run can stop the tunnel after this one, so the
            timer may go.
    """
    started = run("systemctl", "start", UNIT) and tunnel_exists()
    if started and last:
        run("systemctl", "stop", f"{TIMER}.timer")
    say("tunnel", started, "" if started else "the tunnel did not start again")


def arm() -> bool:
    return run(
        "systemd-run",
        "--quiet",
        "--collect",
        f"--unit={TIMER}",
        f"--on-active={STOP_LIMIT}s",
        "--timer-property=AccuracySec=1s",
        "systemctl",
        "start",
        UNIT,
    )


def raise_interrupted(_number: int, _frame: object) -> None:
    on_signals(signal.SIG_IGN)
    raise Interrupted


def on_signals(action: Any) -> None:
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, action)


def tried(found: Any) -> tuple[list[str], bool]:
    """Args:
        found: what the tries in the network of the box brought.

    Returns:
        The ways that led out, and whether every way was tried.
    """
    said = found if isinstance(found, dict) else {}
    out = said.get("out")
    known = isinstance(out, list) and all(way in WAYS_OUT for way in out)
    ways = [way for way in WAYS_OUT if isinstance(out, list) and way in out]
    return ways, known and said.get("broken") == []


def try_to_escape(box: Box) -> None:
    mark = secrets.token_hex(12)
    with Watch(mark) as watch:
        ways, complete = tried(box.send("escape", mark, limit=30))
    if watch.seen - box.interfaces():
        ways.append("a packet past the bridge")
    if ways:
        say("3", False, f"this got out: {', '.join(ways)}")
    elif not complete:
        say("3", False, "the box could not try every way out")
    elif not watch.sent >= EVERY_KIND:
        say("3", False, "the Pi did not see the box try")
    elif tunnel_exists():
        say("3", False, "the tunnel came back too early; run the check again")
    elif watch.lost:
        say("3", False, "too much traffic to be sure; run the check again")
    else:
        say("3", True, "")


def stop_and_try(box: Box) -> None:
    on_signals(raise_interrupted)
    if not arm():
        say("3", False, "another check is still running; wait a minute")
        say("tunnel", True, "")
        return
    try:
        if run("systemctl", "stop", UNIT) and not tunnel_exists():
            try_to_escape(box)
        else:
            say("3", False, "the tunnel could not be stopped")
    except Interrupted:
        pass
    finally:
        on_signals(signal.SIG_IGN)
        restore(last=True)


def wait_for_chat(box: Box) -> None:
    end = time.monotonic() + CHAT_LIMIT
    detail = "the agent does not run"
    while time.monotonic() < end:
        apps = box.ask("chat", limit=40, enter=AGENT)
        if apps == {}:
            say("chat", True, "no chat app is set up, so this is his web page only")
            return
        if isinstance(apps, dict) and set(apps) <= set(CHAT_APPS):
            away = [name for name in sorted(apps) if apps[name] is not True]
            if not away:
                say("chat", True, "")
                return
            detail = f"not connected: {', '.join(away)}"
        time.sleep(CHAT_PAUSE)
    say("chat", False, detail)


def main(argv: list[str]) -> int:
    """Args:
        argv: phase, instance, project, bridge and in_box.py.

    Returns:
        0 when the phase ran to its end, whatever it found.
    """
    phase, instance, project, bridge, program = argv
    box = Box(instance, project, bridge, base64.b64decode(program))
    if phase == "restore":
        on_signals(signal.SIG_IGN)
        restore(last=False)
    elif not CONFIG.exists():
        say("installed", False, "")
    elif phase == "look":
        look_at_address(box)
        look_at_lookups(box)
    elif phase == "stop":
        stop_and_try(box)
    elif phase == "chat":
        wait_for_chat(box)
    else:
        raise ValueError(phase)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
