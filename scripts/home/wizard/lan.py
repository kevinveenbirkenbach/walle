from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from fnmatch import fnmatch
from typing import Any

from .sticks import known
from .terminal import Stop, Terminal

FIELDS = 10
SECONDS = 30
ESCAPE = re.compile(r"\\([0-9]{3})")


@dataclass(frozen=True)
class Found:
    name: str
    address: str
    title: str


def look() -> str:
    """
    Returns:
        What avahi-browse found in the home network of this computer.

    Raises:
        Stop: avahi-browse is missing or failed.
    """
    if shutil.which("avahi-browse") is None:
        raise Stop("avahi-browse is missing; install the package avahi-utils")
    done = subprocess.run(
        ["avahi-browse", "--all", "--resolve", "--parsable", "--terminate"],
        capture_output=True,
        text=True,
        check=False,
        timeout=SECONDS,
    )
    if done.returncode:
        raise Stop(f"avahi-browse failed: {done.stderr.strip()}")
    return done.stdout


def _plain(text: str) -> str:
    raw = ESCAPE.sub(lambda match: chr(int(match[1])), text)
    return raw.encode("latin-1", "replace").decode("utf-8", "replace")


def _fits(entry: dict[str, Any], name: str, text: str) -> bool:
    if not fnmatch(name.lower(), str(entry.get("name", "*")).lower()):
        return False
    given = dict(
        part.partition("=")[::2] for part in re.findall(r'"([^"]*)"', text.lower())
    )
    wanted = entry.get("properties", {})
    return all(
        key.lower() in given and fnmatch(given[key.lower()], str(value).lower())
        for key, value in wanted.items()
    )


def usable(listing: str, integrations: list[dict[str, Any]]) -> list[Found]:
    """
    Args:
        listing: what look returned.
        integrations: what Home Assistant can recognise.

    Returns:
        The devices it can use without an account of the maker.
    """
    skip = {*known()["needs_account"], *known()["cameras_and_locks"]}
    local = [
        entry
        for entry in integrations
        if str(entry["class"]).startswith("local_") and entry["domain"] not in skip
    ]
    found = set()
    for line in listing.splitlines():
        fields = line.split(";", FIELDS - 1)
        if len(fields) != FIELDS or fields[0] != "=" or fields[2] != "IPv4":
            continue
        kind, name = f"{fields[4]}.local.", _plain(fields[3])
        for entry in local:
            if entry["kind"] == kind and _fits(entry, f"{name}.{kind}", fields[9]):
                found.add(Found(name, fields[7], entry["title"]))
    return sorted(found, key=lambda one: (one.title, one.name))


def show(terminal: Terminal, found: list[Found]) -> None:
    """
    Args:
        terminal: shows them to the owner.
        found: what usable returned.
    """
    if not found:
        terminal.tell("I found no device that Home Assistant can use without a cloud.")
        return
    terminal.tell("Home Assistant can use these without an account of the maker:")
    for one in found:
        terminal.tell(f"  {one.title}: {one.name}, {one.address}")
    terminal.tell(
        "To use one, allow its address: add a line under home.network.lan_egress in",
        "access.yml and run make deploy-home. Then add it in Home Assistant under",
        "Settings, Devices and services, Add integration, with that address.",
    )
