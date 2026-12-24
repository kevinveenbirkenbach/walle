from __future__ import annotations

import json
import re
import socket
import urllib.error
import urllib.request
from dataclasses import asdict
from ipaddress import ip_address
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from ..walle_home.policy import MATRIX_ID
from ..walle_home.policy import Chat as Settings
from .hub import Hub, HubError
from .lan import allow
from .terminal import Stop, Terminal

ROOM = re.compile(r"![^\s:]+(:\S+)?")
SECONDS = 20
LEVELS = {"users": {}, "users_default": 0, "kick": 50, "ban": 50, "redact": 50}


class Matrix:
    def __init__(self, homeserver: str, token: str) -> None:
        """
        Args:
            homeserver: its address, starting with https://.
            token: the access token of the home's own account.
        """
        self._base = f"{homeserver}/_matrix/client/v3"
        self._token = token

    def ask(self, method: str, path: str) -> dict[str, Any] | None:
        """
        Args:
            method: GET or POST.
            path: the path below the client API.

        Returns:
            The answer, or None when there is nothing at that path.

        Raises:
            Stop: the server cannot be reached or refuses the token.
        """
        request = urllib.request.Request(
            f"{self._base}{path}",
            method=method,
            data=b"{}" if method == "POST" else None,
            headers={"Authorization": f"Bearer {self._token}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=SECONDS) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as err:
            if err.code == 404 and method == "GET":
                return None
            raise Stop(f"the Matrix server answered {err.code} to {path}") from err
        except (OSError, ValueError) as err:
            raise Stop(f"the Matrix server gives no answer: {err}") from err


def _person(terminal: Terminal, question: str) -> str:
    while not MATRIX_ID.fullmatch(name := terminal.text(question)):
        terminal.tell("That is no Matrix ID; it looks like @name:example.org")
    return name


def _residents(terminal: Terminal) -> list[str]:
    terminal.tell(
        "Everybody you name now can say yes to every device on ask and can end an alarm.",
        "Name only people whose yes shall count.",
    )
    people = [_person(terminal, "Matrix ID of a resident who may say yes:")]
    while (more := terminal.maybe("Another one? Press Enter if not.")) != "":
        if MATRIX_ID.fullmatch(more):
            people.append(more)
        else:
            terminal.tell("That is no Matrix ID; it looks like @name:example.org")
    return people


def _near(homeserver: str, ways: Path) -> bool:
    parts = urlsplit(homeserver)
    try:
        port = 443 if parts.port is None else parts.port
        found = socket.getaddrinfo(parts.hostname, port, socket.AF_INET)
    except OSError:
        return False
    address, port = found[0][4]
    return ip_address(address).is_private and allow(ways, address, port)


def greet(terminal: Terminal, hub: Hub, homeserver: str, ways: Path) -> bool:
    """
    Args:
        terminal: asks the owner.
        hub: the signed-in connection.
        homeserver: the address of the Matrix server.
        ways: the list of addresses at home that the box may reach.

    Returns:
        Whether the owner has to give the chat again.
    """
    terminal.tell("Home Assistant writes a test message into the chat now.")
    try:
        hub.ask("walle_home/hello")
    except HubError as err:
        terminal.tell(f"THE CHAT DOES NOT WORK, so no warning leaves the flat: {err}")
        if not _near(homeserver, ways):
            return True
        terminal.tell(
            "The Matrix server stands in your home, and the box may not reach it yet.",
            f"I wrote its address into {ways}. Run make deploy-home, then this again.",
        )
        return False
    if terminal.yes("Did the message arrive?"):
        return False
    terminal.tell("Then the room is wrong. Look at its internal room ID.")
    return True


def _only_residents_rule(matrix: Matrix, place: str, agent: str) -> None:
    joining = matrix.ask("GET", f"/rooms/{place}/state/m.room.join_rules") or {}
    if joining.get("join_rule") == "public":
        raise Stop("anybody can join this room; make it one that needs an invitation")
    made = matrix.ask("GET", f"/rooms/{place}/state/m.room.create?format=event") or {}
    start = made["content"] if "content" in made else made
    if agent in (made.get("sender"), *start.get("additional_creators", [])):
        raise Stop(f"{agent} made this room, so he rules it; let a resident make one")
    answer = matrix.ask("GET", f"/rooms/{place}/state/m.room.power_levels") or {}
    levels = LEVELS | answer
    his = {agent: levels["users_default"]} | levels["users"]
    if his[agent] >= min(levels["kick"], levels["ban"], levels["redact"]):
        raise Stop(
            f"{agent} could throw the home out of this room. Give him the role "
            "Default in the room settings, then start this again"
        )


def _different(matrix: Matrix, agent: str, residents: list[str]) -> None:
    own = (matrix.ask("GET", "/account/whoami") or {}).get("user_id")
    if own is None or own == agent or own in residents or agent in residents:
        raise Stop(f"{own}, walle and the residents must be different accounts")


def _all_there(
    terminal: Terminal, matrix: Matrix, place: str, people: list[str]
) -> None:
    answer = matrix.ask("GET", f"/rooms/{place}/joined_members") or {}
    away = [person for person in people if person not in answer.get("joined", {})]
    if not away:
        return
    terminal.tell(
        f"Not in the room yet: {', '.join(away)}.",
        "A name with a typing mistake never counts.",
    )
    if not terminal.yes("Is every name right, and will they join?"):
        raise Stop("I changed nothing; start this again and type the right names")


def others(terminal: Terminal, settings: Settings, token: str) -> dict[str, Any]:
    """
    Args:
        terminal: asks the owner who may say yes from now on.
        settings: the chat section of the policy.
        token: the access token of the home's account.

    Returns:
        The chat section with the new residents.

    Raises:
        Stop: the server cannot be used, or a name is wrong.
    """
    matrix, residents = Matrix(settings.homeserver, token), _residents(terminal)
    _different(matrix, settings.agent, residents)
    _all_there(terminal, matrix, quote(settings.room, safe=""), residents)
    return asdict(settings) | {"residents": residents}


def settle(terminal: Terminal) -> tuple[dict[str, Any] | None, str | None]:
    """
    Args:
        terminal: asks the owner.

    Returns:
        The chat section of the policy and the token of the home's account; both None without a chat.

    Raises:
        Stop: the server, the token or the room cannot be used.
    """
    terminal.tell(
        "Devices on ask wait for a resident's yes. Home Assistant asks for it in a",
        "Matrix room, with an account of its own, not with walle's account.",
    )
    if not terminal.yes("Do you have a Matrix room and an account for the home?"):
        terminal.tell(
            "Then walle cannot switch devices on ask, and NO WARNING LEAVES THE FLAT:",
            "smoke and water only ring there. You can add the chat later.",
        )
        return None, None
    homeserver = terminal.text("Address of the Matrix server (https://...):").rstrip(
        "/"
    )
    if not homeserver.startswith("https://"):
        raise Stop("the address does not start with https://")
    token = terminal.secret("Access token of the home's account (not shown):")
    matrix = Matrix(homeserver, token)
    agent = _person(terminal, "walle's own Matrix ID:")
    residents = _residents(terminal)
    _different(matrix, agent, residents)
    room = terminal.text("Internal room ID (Element: room settings, Advanced):")
    if not ROOM.fullmatch(room):
        raise Stop("that is no room ID; it starts with an exclamation mark")
    place = quote(room, safe="")
    matrix.ask("POST", f"/join/{place}")
    if matrix.ask("GET", f"/rooms/{place}/state/m.room.encryption") is not None:
        raise Stop(
            "this room is encrypted, and Home Assistant could not read the answers; "
            "make a room without encryption for it"
        )
    _only_residents_rule(matrix, place, agent)
    _all_there(terminal, matrix, place, [agent, *residents])
    chat = {"homeserver": homeserver, "room": room, "agent": agent}
    return chat | {"residents": residents}, token
