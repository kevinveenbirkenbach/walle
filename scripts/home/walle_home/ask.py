from __future__ import annotations

import logging
import re
import secrets
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import policy as rulebook
from . import things as devices

if TYPE_CHECKING:
    from .home import Home

VALID_SECONDS = 5 * 60
REST_SECONDS = 10 * 60
KEEP_SECONDS = 60 * 60
MOST_OPEN = 3
YES = frozenset({"yes", "ja"})
ANSWER = re.compile(r"(yes|ja|no|nein)\s+([0-9]{4})", re.IGNORECASE)
WAITING, SWITCHING = "waiting", "switching"
_LOGGER = logging.getLogger(__name__)


@dataclass
class Request:
    number: str
    code: str
    key: str
    room: str
    name: str
    action: str
    until: float
    answer: dict[str, Any]

    def open(self, now: float) -> bool:
        return self.answer["result"] == WAITING and now < self.until


class Asks:
    def __init__(self, home: Home) -> None:
        """
        Args:
            home: gives the policy, the chat and Home Assistant.
        """
        self._home = home
        self._requests: dict[str, Request] = {}
        self._rest: dict[str, float] = {}

    def _open(self, now: float) -> list[Request]:
        self._requests = {
            number: request
            for number, request in self._requests.items()
            if now - request.until < KEEP_SECONDS
        }
        return [request for request in self._requests.values() if request.open(now)]

    def ask(self, thing: devices.Thing, action: str) -> dict[str, Any]:
        """
        Args:
            thing: the device on ask.
            action: on or off.

        Returns:
            waiting with the number of the request, or refused with a reason.
        """
        now = time.time()
        if self._home.chat is None:
            return _refused("no chat is set up in which a resident could say yes")
        opened = self._open(now)
        for request in opened:
            if request.key == thing.unit.key:
                return _refused("a question about this device is already open")
        if len(opened) >= MOST_OPEN:
            return _refused("too many questions are open")
        if now < self._rest.get(thing.unit.key, 0.0):
            return _refused("a resident said no a few minutes ago")
        taken = {request.code for request in opened}
        code = next(c for c in iter(_code, None) if c not in taken)
        request = Request(
            number=secrets.token_hex(4),
            code=code,
            key=thing.unit.key,
            room=thing.room,
            name=thing.name,
            action=action,
            until=now + VALID_SECONDS,
            answer={"result": WAITING},
        )
        self._requests[request.number] = request
        self._home.chat.say(
            f"walle wants to switch {action}: {thing.name} ({thing.room}). "
            f"Write: yes {code} or no {code}. After 5 minutes it counts as no.",
            request.until,
        )
        return {"result": WAITING, "request": request.number}

    def check(self, number: str) -> dict[str, Any]:
        """
        Args:
            number: the number of a request.

        Returns:
            waiting, switching, done, failed, no, expired or unknown request.
        """
        request = self._requests.get(number)
        if request is None:
            return {"result": "unknown request"}
        if request.answer["result"] == WAITING and time.time() >= request.until:
            return {"result": "expired"}
        return request.answer

    async def heard(self, sender: str, text: str) -> None:
        """
        Args:
            sender: the Matrix ID that wrote it.
            text: the message.
        """
        match = ANSWER.fullmatch(text)
        policy = self._home.policy
        if match is None or policy is None or policy.chat is None:
            return
        if sender not in policy.chat.residents:
            _LOGGER.warning("an answer came from somebody who is no resident")
            return
        for request in self._open(time.time()):
            if request.code == match[2]:
                await self._answered(request, match[1].lower() in YES)
                return
        self._say("This number belongs to no open question.")

    async def _answered(self, request: Request, yes: bool) -> None:
        place = f"{request.name} ({request.room})"
        if not yes:
            request.answer = {"result": "no"}
            self._rest[request.key] = time.time() + REST_SECONDS
            self._say(f"{place} stays as it is.")
            return
        request.answer = {"result": SWITCHING}
        thing = self._home.find_key(request.key)
        if thing is None or not self._home.may_ask(thing):
            request.answer = _refused("the rule of this device has changed")
        else:
            request.answer = await devices.switch(
                self._home.hass, thing.unit.switch, request.action
            )
        answer = request.answer
        if answer["result"] == "done":
            self._say(f"{place} is {answer['state']}.")
        elif answer["result"] == "sent":
            self._say(f"{place}: sent, but {answer['reason']}.")
        else:
            self._say(f"{place} was not switched: {answer['reason']}.")

    def _say(self, text: str) -> None:
        if self._home.chat is not None:
            self._home.chat.say(text, None)


def _code() -> str:
    return f"{secrets.randbelow(10000):04d}"


def _refused(reason: str) -> dict[str, Any]:
    return {"result": "refused", "reason": reason}


def may_switch(policy: rulebook.Policy, thing: devices.Thing) -> bool:
    """
    Args:
        policy: the owner's policy.
        thing: the device.

    Returns:
        Whether it can be switched at all: not forbidden and its stage is on.
    """
    return (
        thing.unit.switch is not None
        and thing.rule != rulebook.NEVER
        and rulebook.switched_on(policy, thing.unit.kind)
    )
