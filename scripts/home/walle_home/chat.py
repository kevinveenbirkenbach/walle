from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

import aiohttp
from homeassistant.helpers.aiohttp_client import async_get_clientsession

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .policy import Chat as Settings

POLL_SECONDS = 30
RETRY_SECONDS = 5
RETRY_MOST = 60
KEEP = 50
OLD_SECONDS = 5 * 60
_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Line:
    text: str
    until: float | None
    number: str


class Chat:
    def __init__(
        self,
        hass: HomeAssistant,
        settings: Settings,
        token: str,
        heard: Callable[[str, str], Awaitable[None]],
    ) -> None:
        """
        Args:
            hass: Home Assistant.
            settings: the chat section of the policy.
            token: the Matrix token of the home's own account.
            heard: called with sender and text of every new message.
        """
        self._hass = hass
        self._settings = settings
        self._base = f"{settings.homeserver}/_matrix/client/v3"
        self._headers = {"Authorization": f"Bearer {token}"}
        self._heard = heard
        self._waiting: deque[Line] = deque(maxlen=KEEP)
        self._wake = asyncio.Event()
        self._tasks: list[asyncio.Task[None]] = []

    def start(self) -> None:
        for name, loop in (("speak", self._speak), ("listen", self._listen)):
            self._tasks.append(
                self._hass.async_create_background_task(loop(), f"walle_home {name}")
            )

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

    def say(self, text: str, until: float | None) -> None:
        """
        Args:
            text: what to write; it is kept until the network is back.
            until: the time after which it must no longer be sent, or None.
        """
        self._waiting.append(Line(text, until, uuid.uuid4().hex))
        self._wake.set()

    async def _call(
        self,
        method: str,
        path: str,
        params: dict[str, str] | None,
        body: dict[str, str] | None,
    ) -> dict[str, Any]:
        async with async_get_clientsession(self._hass).request(
            method,
            f"{self._base}{path}",
            headers=self._headers,
            params=params,
            json=body,
            timeout=aiohttp.ClientTimeout(total=POLL_SECONDS + 15),
        ) as response:
            response.raise_for_status()
            return await response.json()

    async def send(self, text: str, number: str) -> None:
        """
        Args:
            text: what to write.
            number: the server drops a second message with the same number.

        Raises:
            aiohttp.ClientError: the server refused or cannot be reached.
            TimeoutError: the server does not answer.
        """
        room = quote(self._settings.room, safe="")
        path = f"/rooms/{room}/send/m.room.message/{number}"
        await self._call("PUT", path, None, {"msgtype": "m.text", "body": text})

    async def _speak(self) -> None:
        pause = RETRY_SECONDS
        while True:
            if not self._waiting:
                self._wake.clear()
                await self._wake.wait()
            line = self._waiting[0]
            if line.until is None or time.time() < line.until:
                try:
                    await self.send(line.text, line.number)
                except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                    _LOGGER.warning("a chat message is still waiting: %s", err)
                    await asyncio.sleep(pause)
                    pause = min(pause * 2, RETRY_MOST)
                    continue
            pause = RETRY_SECONDS
            if self._waiting and self._waiting[0] is line:
                self._waiting.popleft()

    async def _listen(self) -> None:
        since: str | None = None
        pause = RETRY_SECONDS
        room = self._settings.room
        wanted = {
            "presence": {"types": []},
            "account_data": {"types": []},
            "room": {
                "rooms": [room],
                "ephemeral": {"types": []},
                "account_data": {"types": []},
                "timeline": {"types": ["m.room.message"]},
            },
        }
        while True:
            params = {"filter": json.dumps(wanted), "timeout": "0"}
            if since is not None:
                params |= {"since": since, "timeout": str(POLL_SECONDS * 1000)}
            try:
                answer = await self._call("GET", "/sync", params, None)
                following = answer["next_batch"]
            except (aiohttp.ClientError, TimeoutError, ValueError, KeyError) as err:
                _LOGGER.warning("the chat cannot be read: %s", err)
                await asyncio.sleep(pause)
                pause = min(pause * 2, RETRY_MOST)
                continue
            pause = RETRY_SECONDS
            if since is not None:
                await self._pass_on(answer, room)
            since = following

    async def _pass_on(self, answer: dict[str, Any], room: str) -> None:
        joined = answer.get("rooms", {}).get("join", {}).get(room, {})
        oldest = (time.time() - OLD_SECONDS) * 1000
        for event in joined.get("timeline", {}).get("events", []):
            content = event.get("content", {})
            sender, text = event.get("sender"), content.get("body")
            if (
                event.get("type") == "m.room.message"
                and event.get("origin_server_ts", 0) >= oldest
                and content.get("msgtype") == "m.text"
                and content.get("m.relates_to", {}).get("rel_type") != "m.replace"
                and isinstance(sender, str)
                and isinstance(text, str)
            ):
                await self._heard(sender, _without_quote(text))


def _without_quote(text: str) -> str:
    lines = [line for line in text.splitlines() if not line.startswith(">")]
    return "\n".join(lines).strip()
