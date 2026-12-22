from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import yaml

from .book import write
from .sticks import known
from .terminal import Stop, Terminal

FIELDS = 10
SECONDS = 30
ESCAPE = re.compile(r"\\([0-9]{3})")


@dataclass(frozen=True)
class Found:
    name: str
    address: str
    port: int
    title: str


def look() -> str:
    """
    Returns:
        What avahi-browse found in the home network of this computer.

    Raises:
        Stop: avahi-browse is missing, failed or did not end.
    """
    if shutil.which("avahi-browse") is None:
        raise Stop("avahi-browse is missing; install the package avahi-utils")
    try:
        done = subprocess.run(
            ["avahi-browse", "--all", "--resolve", "--parsable", "--terminate"],
            capture_output=True,
            text=True,
            check=False,
            timeout=SECONDS,
        )
    except subprocess.TimeoutExpired as err:
        raise Stop(f"avahi-browse did not end within {SECONDS} seconds") from err
    if done.returncode:
        raise Stop(f"avahi-browse failed: {done.stderr.strip()}")
    return done.stdout


def _plain(text: str) -> str:
    raw = ESCAPE.sub(lambda match: chr(int(match[1])), text)
    return raw.encode("latin-1", "replace").decode("utf-8", "replace")


def _fits(entry: dict[str, Any], name: str, text: str) -> bool:
    if "name" in entry and not fnmatch(name.lower(), str(entry["name"]).lower()):
        return False
    given = dict(
        part.partition("=")[::2] for part in re.findall(r'"([^"]*)"', text.lower())
    )
    if "properties" not in entry:
        return True
    return all(
        key.lower() in given and fnmatch(given[key.lower()], str(value).lower())
        for key, value in entry["properties"].items()
    )


def _matches(fields: list[str], integrations: list[dict[str, Any]]) -> set[Found]:
    kind, name = f"{fields[4]}.local.", _plain(fields[3])
    return {
        Found(name, fields[7], int(fields[8]), entry["title"])
        for entry in integrations
        if entry["kind"] == kind and _fits(entry, f"{name}.{kind}", fields[9])
    }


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
    found: set[Found] = set()
    for line in listing.splitlines():
        fields = line.split(";", FIELDS - 1)
        if len(fields) == FIELDS and fields[0] == "=" and fields[2] == "IPv4":
            found |= _matches(fields, local)
    return sorted(found, key=lambda one: (one.title, one.name))


def allowed(path: Path) -> list[dict[str, Any]]:
    """
    Args:
        path: the list in the live inventory.

    Returns:
        The addresses in the home network that Home Assistant may reach.
    """
    return yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else []


def allow(path: Path, address: str, port: int) -> bool:
    """
    Args:
        path: the list in the live inventory.
        address: a device or a server in the home network.
        port: its port.

    Returns:
        Whether it is new; then the box has to be deployed again.
    """
    known, line = (
        allowed(path),
        {"cidr": f"{address}/32", "proto": "tcp", "port": port},
    )
    if line in known:
        return False
    write(path, yaml.safe_dump([*known, line]))
    return True


def choose(terminal: Terminal, found: list[Found], path: Path) -> bool:
    """
    Args:
        terminal: asks the owner.
        found: what usable returned.
        path: the list in the live inventory.

    Returns:
        Whether Home Assistant may reach a new address.
    """
    if not found:
        terminal.tell("I found no device that Home Assistant can use without a cloud.")
        return False
    terminal.tell("Home Assistant can use these without an account of the maker:")
    for one in found:
        terminal.tell(f"  {one.title}: {one.name}, {one.address}")
    new = False
    for one in found:
        if terminal.yes(f"Do you want to use {one.title}: {one.name}?"):
            new = allow(path, one.address, one.port) or new
            terminal.tell(
                "After the next make deploy-home, add it in Home Assistant: Settings,",
                f"Devices and services, Add integration, {one.title}, {one.address}.",
                "Then run make setup-home again, it asks for its room and name.",
            )
    return new
