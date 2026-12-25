from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

import aiohttp
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as clock

from . import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .policy import Chat as Settings

POLL_SECONDS = 30
RETRY_SECONDS = 5
RETRY_MOST = 60
KEEP = 500
KEEP_SENT = 2000
OLD_SECONDS = 5 * 60
LATE_SECONDS = 2 * 60
Heard = Callable[[str, str, str | None], Awaitable[None]]
_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Line:
    text: str
    until: float | None
    made: float
    number: str


class Outbox:
    def __init__(self, hass: HomeAssistant) -> None:
        """
        Args:
            hass: Home Assistant.
        """
        self._store: Store[list[dict[str, Any]]] = Store(hass, 1, f"{DOMAIN}.outbox")
        self._lines: deque[Line] = deque(maxlen=KEEP)
        self._sent: dict[str, str] = {}
        self._wake = asyncio.Event()

    async def load(self) -> None:
        try:
            saved = await self._store.async_load() or []
            self._lines.extend([Line(**line) for line in saved])
        except Exception:
            _LOGGER.exception("the messages that waited before the start are lost")

    def put(self, text: str, until: float | None) -> str:
        """
        Args:
            text: what to write; it is kept until the network is back.
            until: the time after which it must no longer be sent, or None.

        Returns:
            The number of this line.
        """
        now = time.time()
        for old in [line for line in self._lines if line.until and line.until <= now]:
            self._lines.remove(old)
        line = Line(text, until, now, uuid.uuid4().hex)
        self._lines.append(line)
        self._wake.set()
        self._keep()
        return line.number

    async def first(self) -> Line:
        """
        Returns:
            The oldest line; it waits for one.
        """
        while not self._lines:
            self._wake.clear()
            await self._wake.wait()
        return self._lines[0]

    def drop(self, line: Line) -> None:
        """
        Args:
            line: it was sent or came too late.
        """
        if self._lines and self._lines[0] is line:
            self._lines.popleft()
            self._keep()

    def sent(self, line: Line, event_id: str) -> None:
        """
        Args:
            line: it stands in the chat now.
            event_id: how the chat calls it.
        """
        self._sent[event_id] = line.number
        for old in list(self._sent)[:-KEEP_SENT]:
            del self._sent[old]
        self.drop(line)

    def number_of(self, event_id: str | None) -> str | None:
        """
        Args:
            event_id: the message that somebody replies to.

        Returns:
            The number of our own line, or None when it is not ours.
        """
        return self._sent.get(event_id)

    def clear(self) -> None:
        if self._lines:
            self._lines.clear()
            self._keep()

    def texts(self) -> list[str]:
        return [line.text for line in self._lines]

    def _keep(self) -> None:
        self._store.async_delay_save(
            lambda: [asdict(line) for line in self._lines if line.until is None], 1
        )


class Chat:
    def __init__(
        self,
        hass: HomeAssistant,
        settings: Settings,
        token: str,
        outbox: Outbox,
    ) -> None:
        """
        Args:
            hass: Home Assistant.
            settings: the chat section of the policy.
            token: the Matrix token of the home's own account.
            outbox: what waits to be written.
        """
        self._hass = hass
        self._settings = settings
        self._base = f"{settings.homeserver}/_matrix/client/v3"
        self._headers = {"Authorization": f"Bearer {token}"}
        self._outbox = outbox
        self.say = outbox.put
        self._tasks: list[asyncio.Task[None]] = []

    def start(self, heard: Heard) -> None:
        """
        Args:
            heard: called with sender, text and the line of ours that it replies to.
        """
        for name, loop in (("speak", self._speak()), ("listen", self._listen(heard))):
            self._tasks.append(
                self._hass.async_create_background_task(loop, f"walle_home {name}")
            )

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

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

    async def send(self, text: str, number: str) -> str:
        """
        Args:
            text: what to write.
            number: the server drops a second message with the same number.

        Returns:
            How the chat calls the message.

        Raises:
            aiohttp.ClientError: the server refused or cannot be reached.
            TimeoutError: the server does not answer.
        """
        room = quote(self._settings.room, safe="")
        path = f"/rooms/{room}/send/m.room.message/{number}"
        body = {"msgtype": "m.text", "body": text}
        return (await self._call("PUT", path, None, body))["event_id"]

    async def _speak(self) -> None:
        pause = RETRY_SECONDS
        while True:
            line = await self._outbox.first()
            if line.until is not None and time.time() >= line.until:
                self._outbox.drop(line)
            else:
                try:
                    event_id = await self.send(_dated(line), line.number)
                except (aiohttp.ClientError, TimeoutError, ValueError, KeyError) as err:
                    _LOGGER.warning("a chat message is still waiting: %s", err)
                    await asyncio.sleep(pause)
                    pause = min(pause * 2, RETRY_MOST)
                    continue
                self._outbox.sent(line, event_id)
            pause = RETRY_SECONDS

    async def _listen(self, heard: Heard) -> None:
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
                "timeline": {
                    "types": ["m.room.message"],
                    "senders": sorted(self._settings.residents),
                    "limit": KEEP,
                },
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
                joined = answer.get("rooms", {}).get("join", {}).get(room, {})
                for event in joined.get("timeline", {}).get("events", []):
                    self._hass.async_create_task(
                        _pass_on(event, heard, self._outbox), "walle_home heard"
                    )
            since = following


async def _pass_on(event: dict[str, Any], heard: Heard, outbox: Outbox) -> None:
    try:
        content = event["content"]
        related = content.get("m.relates_to") or {}
        fresh = event["origin_server_ts"] >= (time.time() - OLD_SECONDS) * 1000
        if (
            event["type"] == "m.room.message"
            and fresh
            and content["msgtype"] == "m.text"
            and related.get("rel_type") != "m.replace"
        ):
            line = outbox.number_of(_replied_to(related))
            await heard(event["sender"], _without_quote(content["body"]), line)
    except Exception:
        _LOGGER.exception("one chat message could not be handled")


def _replied_to(related: dict[str, Any]) -> str | None:
    """
    Args:
        related: what the message says about other messages.

    Returns:
        The message that somebody chose to reply to, or None. A message in a
        thread names one too, only for old programs; that is no reply.
    """
    if related.get("is_falling_back"):
        return None
    return (related.get("m.in_reply_to") or {}).get("event_id")


def _dated(line: Line) -> str:
    if time.time() - line.made < LATE_SECONDS:
        return line.text
    when = clock.as_local(clock.utc_from_timestamp(line.made))
    return f"{when:%Y-%m-%d %H:%M}: {line.text}"


def _without_quote(text: str) -> str:
    lines = [line for line in text.splitlines() if not line.startswith(">")]
    return "\n".join(lines).strip()
