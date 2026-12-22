from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import quote

from ..walle_home.policy import MATRIX_ID
from .terminal import Stop, Terminal

ROOM = re.compile(r"![^\s:]+(:\S+)?")
SECONDS = 20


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
            raise Stop(f"the Matrix server does not answer: {err}") from err


def _person(terminal: Terminal, question: str) -> str:
    while not MATRIX_ID.fullmatch(name := terminal.text(question)):
        terminal.tell("That is no Matrix ID; it looks like @name:example.org")
    return name


def _residents(terminal: Terminal) -> list[str]:
    people = [_person(terminal, "Matrix ID of a resident who may say yes:")]
    while (more := terminal.maybe("Another one? Press Enter if not.")) != "":
        if MATRIX_ID.fullmatch(more):
            people.append(more)
        else:
            terminal.tell("That is no Matrix ID; it looks like @name:example.org")
    return people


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
        terminal.tell("Then walle cannot switch devices on ask. You can add it later.")
        return None, None
    homeserver = terminal.text("Address of the Matrix server (https://...):").rstrip(
        "/"
    )
    if not homeserver.startswith("https://"):
        raise Stop("the address does not start with https://")
    token = terminal.secret("Access token of the home's account (not shown):")
    matrix = Matrix(homeserver, token)
    own = (matrix.ask("GET", "/account/whoami") or {}).get("user_id")
    agent = _person(terminal, "walle's own Matrix ID:")
    residents = _residents(terminal)
    if own is None or own == agent or own in residents or agent in residents:
        raise Stop(f"{own}, walle and the residents must be different accounts")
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
    chat = {"homeserver": homeserver, "room": room, "agent": agent}
    return chat | {"residents": residents}, token
