#!/usr/bin/env python3
# Param: $1 - phase: look, stop, chat or restore
# Param: $2 - Incus instance of the box
# Param: $3 - Incus project of that instance
# Param: $4 - bridge the box hangs on
# Param: $5 - in_box.py as base64, run inside the box
from __future__ import annotations

import base64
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
INTERFACES = Path("/sys/class/net")
AGENT = ("docker", "exec", "-i", "hermes")


class Interrupted(Exception):
    pass


def answer(command: list[str], program: bytes, limit: float) -> Any:
    """Args:
        command: a Python that reads its program from stdin, and its arguments.
        program: in_box.py.
        limit: seconds.

    Returns:
        What the task answered, or None when it did not run through.
    """
    try:
        done = subprocess.run(
            command, input=program, capture_output=True, timeout=limit, check=False
        )
        return json.loads(done.stdout) if done.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


@dataclass(frozen=True)
class Box:
    instance: str
    project: str
    bridge: str
    program: bytes

    def ask(self, *args: str, limit: float, enter: tuple[str, ...] = ()) -> Any:
        """Args:
            args: task of in_box.py and its arguments.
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
    print(f"VPN-CHECK|{line}|{'yes' if good else 'no'}|{detail}", flush=True)


def run(*command: str) -> bool:
    return not subprocess.run(command, capture_output=True, check=False).returncode


class Watch:
    """
    Args:
        marks: texts looked for in every packet of every interface.
    """

    def __init__(self, *marks: str):
        self.marks = [mark.encode() for mark in marks]
        self.seen: set[str] = set()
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
            data = data.lower()
            if any(mark in data for mark in self.marks):
                self.seen.add(origin[0])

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


def look_at_address(box: Box) -> None:
    home = answer(["python3", "-", "address"], box.program, 60)
    seen = box.ask("address", limit=60)
    if not home or not home["address"]:
        say("1", False, "the Pi could not ask the internet for its own address")
    elif seen is None:
        say("1", False, "the box did not answer")
    elif seen["ipv6"]:
        say("1", False, "the box reaches the internet over IPv6, past the tunnel")
    elif seen["address"]:
        same = seen["address"] == home["address"]
        say("1", not same, "the box shows the address of your flat" if same else "")
    elif not tunnel_exists():
        say("1", False, "the tunnel is not running")
    elif handshake_fresh():
        say("1", False, "the tunnel is up, but the box gets nothing through it")
    else:
        say("1", False, "the provider does not answer; is the plan still paid?")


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
        say("2", answered, "" if answered else "the lookup got no answer")


def restore() -> None:
    started = run("systemctl", "start", UNIT) and tunnel_exists()
    if started:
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
    raise Interrupted


def on_signals(action: Any) -> None:
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGPIPE):
        signal.signal(number, action)


def try_to_escape(box: Box) -> None:
    mark = secrets.token_hex(12)
    with Watch(mark) as watch:
        found = box.ask("escape", mark, limit=30)
    ways = set(found["out"]) if found else set()
    if watch.seen - box.interfaces():
        ways.add("a packet past the bridge")
    if ways:
        say("3", False, f"this got out: {', '.join(sorted(ways))}")
    elif found is None or found["broken"]:
        say("3", False, "the box could not try every way out")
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
        restore()


def wait_for_chat(box: Box) -> None:
    end = time.time() + CHAT_LIMIT
    detail = "the agent does not run"
    while time.time() < end:
        apps = box.ask("chat", limit=40, enter=AGENT)
        if apps == {}:
            detail = "no chat app is set up"
            break
        if apps and all(apps.values()):
            say("chat", True, "")
            return
        if apps:
            away = sorted(name for name, connected in apps.items() if not connected)
            detail = f"not connected: {', '.join(away)}"
        time.sleep(3)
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
        restore()
    elif not run("systemctl", "cat", UNIT):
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
