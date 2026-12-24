from __future__ import annotations

import logging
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
MOST_UNANSWERED = 6
YES = frozenset({"yes", "ja"})
NO = frozenset({"no", "nein"})
WAITING, SWITCHING = "waiting", "switching"
COLD = "Say yes only when its lamp is off and its fan stands still. "
_LOGGER = logging.getLogger(__name__)


@dataclass
class Request:
    number: str
    line: str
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

    def _unanswered(self, now: float) -> int:
        return sum(
            request.answer["result"] == WAITING and now >= request.until
            for request in self._requests.values()
        )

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
        if thing.unit.key in self._rest and now < self._rest[thing.unit.key]:
            return _refused("the residents were asked a few minutes ago")
        if self._unanswered(now) >= MOST_UNANSWERED:
            return _refused("nobody has answered for a while")
        until = now + VALID_SECONDS
        first = COLD if thing.cools and action == "off" else ""
        request = Request(
            number=secrets.token_hex(4),
            line=self._home.chat.say(
                f"walle wants to switch {action}: {thing.name} ({thing.room}). {first}"
                "Use Reply on this message and write yes or no. "
                "After 5 minutes it counts as no.",
                until,
            ),
            key=thing.unit.key,
            room=thing.room,
            name=thing.name,
            action=action,
            until=until,
            answer={"result": WAITING},
        )
        self._requests[request.number] = request
        self._rest[request.key] = until + REST_SECONDS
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

    async def heard(self, sender: str, word: str, line: str | None) -> None:
        """
        Args:
            sender: the Matrix ID that wrote it.
            word: the message in small letters.
            line: the message of the home that it replies to, or None.
        """
        policy, opened = self._home.policy, self._open(time.time())
        if word not in YES | NO or policy is None or policy.chat is None:
            return
        if sender not in policy.chat.residents:
            _LOGGER.warning("an answer came from somebody who is no resident")
            return
        for request in opened:
            if request.line == line:
                await self._answered(request, word in YES)
                return
        if line is not None:
            self._say("This question is closed.")
        elif opened:
            self._say("Use Reply on my question, so that I know what you mean.")

    async def _answered(self, request: Request, yes: bool) -> None:
        place = f"{request.name} ({request.room})"
        if not yes:
            request.answer = {"result": "no"}
            self._rest[request.key] = time.time() + REST_SECONDS
            self._say(f"{place} stays as it is.")
            return
        self._rest.pop(request.key, None)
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
            self._home.chat.say(text, time.time() + VALID_SECONDS)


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
