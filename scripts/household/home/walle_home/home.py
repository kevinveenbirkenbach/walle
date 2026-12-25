from __future__ import annotations

import asyncio
import dataclasses
import logging
import re
import time
import uuid
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import aiohttp
import voluptuous as vol
import yaml
from homeassistant.components import persistent_notification, websocket_api
from homeassistant.core import callback
from homeassistant.helpers import entity_registry, llm
from homeassistant.helpers.event import async_track_time_interval

from . import DOMAIN
from . import policy as rulebook
from . import things as devices
from .ask import Asks, may_switch
from .chat import Chat, Outbox
from .door import Door
from .guard import Guard
from .tools import WalleAPI

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import HomeAssistant

LOOK_AGAIN = timedelta(seconds=5)
QUIET = frozenset({"quiet", "leise", "ruhe"})
OVER = frozenset({"over", "vorbei"})
WHICH = "Use Reply on the alarm that you mean. I ended nothing."
HELLO = "Hello from your home. Alarms and questions will come here."
SHA256 = re.compile(r"[0-9a-f]{64}")
NO_QUIET = ("00:00", "00:00")
_LOGGER = logging.getLogger(__name__)


class Home:
    def __init__(self, hass: HomeAssistant) -> None:
        """
        Args:
            hass: Home Assistant.
        """
        self.hass = hass
        self.policy: rulebook.Policy | None = None
        self.token_hash: str | None = None
        self.chat: Chat | None = None
        self.asks = Asks(self)
        self._outbox = Outbox(hass)
        self._last_good: rulebook.Policy | None = None
        self._folder = Path(hass.config.path(DOMAIN))
        self._seen: tuple[bytes | None, bytes | None] | None = None
        self._chat_from: tuple[rulebook.Chat | None, str | None] | None = None
        self._loading = asyncio.Lock()
        self._guard = Guard(self)
        self._door = Door(self)
        self._undo: list[Callable[[], None]] = []

    async def start(self) -> None:
        await self._outbox.load()
        try:
            await self._reload()
        finally:
            await self._guard.start()
        websocket_api.async_register_command(self.hass, _list_units)
        websocket_api.async_register_command(self.hass, _say_hello)
        self._undo = [
            async_track_time_interval(self.hass, self._reload, LOOK_AGAIN),
            llm.async_register_api(self.hass, WalleAPI(self)),
        ]
        try:
            await self._door.start()
        except OSError as err:
            _LOGGER.error("walle cannot be served: %s", err)

    async def stop(self) -> None:
        for undo in self._undo:
            undo()
        await self._door.stop()
        self._guard.stop()
        if self.chat is not None:
            await self.chat.stop()

    @property
    def quiet(self) -> tuple[str, str]:
        return self._last_good.quiet if self._last_good else NO_QUIET

    @property
    def ruled(self) -> bool:
        return self._last_good is not None

    def write(self, text: str) -> str | None:
        """
        Args:
            text: goes into the chat, later when the chat or the network is not there yet.

        Returns:
            The number of this line, or None without a chat.
        """
        if self._last_good is None or self._last_good.chat is not None:
            return self._outbox.put(text, None)
        return None

    def entry(self, key: str) -> rulebook.Entry | None:
        """
        Args:
            key: the key of a device.

        Returns:
            Its line in the last good policy, or None.
        """
        return self._last_good.devices.get(key) if self._last_good else None

    def name(self, unit: devices.Unit) -> str:
        """
        Args:
            unit: the device.

        Returns:
            Its name and room, or the maker's name as long as it has none.
        """
        entry = self.entry(unit.key)
        return f"{entry.name} ({entry.room})" if entry else unit.label

    def kept_on(self) -> dict[str, str]:
        """
        Returns:
            Name and room of each device that must always be on, by its key.
        """
        lines = self._last_good.devices if self._last_good else {}
        return {
            key: f"{entry.name} ({entry.room})"
            for key, entry in lines.items()
            if entry.guard == rulebook.MUST_BE_ON
        }

    def spot(self, key: str) -> str | None:
        """
        Args:
            key: the key of a device that walle must not see.

        Returns:
            Its room alone, or None when nobody told it or when it locks something.
        """
        entry = self.entry(key)
        unit = next((one for one in devices.units(self.hass) if one.key == key), None)
        if entry is None or unit is None or unit.forbidden:
            return None
        if rulebook.locks(f"{unit.maker} {unit.label}", entry):
            return None
        return f"{devices.SOMETHING} ({entry.room})"

    def hidden(self) -> set[str]:
        """
        Returns:
            The keys of the devices that walle must not see; without rules, of all.
        """
        if self._last_good is None:
            return {unit.key for unit in devices.units(self.hass)}
        found = devices.things(self.hass, self._last_good)
        return {thing.unit.key for thing in found if thing.rule == rulebook.NEVER}

    def label(self, entity_id: str) -> str:
        """
        Args:
            entity_id: an entity of a device.

        Returns:
            The name of its device.
        """
        if (unit := self._reader(entity_id)) is not None:
            return self.name(unit)
        entry = entity_registry.async_get(self.hass).async_get(entity_id)
        return (entry and (entry.name or entry.original_name)) or entity_id

    def place(self, entity_id: str) -> str:
        """
        Args:
            entity_id: a sensor that raised an alarm.

        Returns:
            Its label for the chat; walle reads there, so of a hidden one only the room.
        """
        unit = self._reader(entity_id)
        if unit is None or unit.key not in self.hidden():
            return self.label(entity_id)
        entry = self.entry(unit.key)
        return f"{devices.NAMELESS} ({entry.room})" if entry else devices.NAMELESS

    def _reader(self, entity_id: str) -> devices.Unit | None:
        entry = entity_registry.async_get(self.hass).async_get(entity_id)
        if entry is None or entry.device_id is None:
            same = [
                u for u in devices.units(self.hass) if entity_id in u.readings.values()
            ]
        else:
            same = [
                u for u in devices.units(self.hass) if u.device_id == entry.device_id
            ]
        return same[0] if same else None

    def visible(self) -> list[devices.Thing]:
        if self.policy is None:
            return []
        return [
            thing
            for thing in devices.things(self.hass, self.policy)
            if thing.rule != rulebook.NEVER
        ]

    def find(self, room: str, name: str) -> devices.Thing | None:
        """
        Args:
            room: the room.
            name: the device.

        Returns:
            The device, or None when it is unknown or must not be shown.
        """
        place = (room.strip().casefold(), name.strip().casefold())
        for thing in self.visible():
            if (thing.room.casefold(), thing.name.casefold()) == place:
                return thing
        return None

    def find_key(self, key: str) -> devices.Thing | None:
        """
        Args:
            key: the key of a device.

        Returns:
            The device, or None when it is unknown or must not be shown.
        """
        return next((t for t in self.visible() if t.unit.key == key), None)

    def may_ask(self, thing: devices.Thing) -> bool:
        """
        Args:
            thing: the device that a resident has just said yes to.

        Returns:
            Whether the policy still lets it be switched.
        """
        return self.policy is not None and may_switch(self.policy, thing)

    async def hello(self) -> None:
        """
        Raises:
            PolicyError: no chat is set up.
            aiohttp.ClientError: the chat server refused or cannot be reached.
            TimeoutError: the chat server does not answer.
        """
        await self._reload()
        if self.chat is None:
            raise rulebook.PolicyError("no chat is set up")
        await self.chat.send(HELLO, uuid.uuid4().hex)

    async def _heard(self, sender: str, text: str, line: str | None) -> None:
        settings = self._last_good.chat if self._last_good else None
        word = text.casefold().strip(" .!")
        if word not in QUIET | OVER:
            await self.asks.heard(sender, word, line)
            return
        if settings is None or sender not in settings.residents:
            _LOGGER.warning("somebody who is no resident wanted to stop an alarm")
            return
        meant = self._guard.meant(line)
        if meant and word in QUIET:
            self._guard.hush(meant)
        elif meant:
            self._guard.judge(meant)
        elif self.chat is not None:
            what = WHICH if self._guard.rings else "This alarm is over already."
            self.chat.say(what, time.time() + 60)

    async def _reload(self, _now: object = None) -> None:
        async with self._loading:
            await self._take()

    async def _take(self) -> None:
        seen = await self.hass.async_add_executor_job(_read, self._folder)
        if seen == self._seen:
            return
        self._seen = seen
        policy_text, secrets_text = seen
        token: str | None = None
        try:
            self.token_hash, token = _secrets(_there("secrets.yml", secrets_text))
            self._fine("secrets")
        except Exception as err:
            self.token_hash = None
            self._complain("secrets", _why("secrets.yml", err))
        try:
            text = _there("policy.yml", policy_text)
            self.policy = self._last_good = rulebook.parse(text)
            self._fine("policy")
        except Exception as err:
            self.policy = None
            self._complain("policy", _why("policy.yml", err))
        await self._talk(self._last_good.chat if self._last_good else None, token)

    async def _talk(self, settings: rulebook.Chat | None, token: str | None) -> None:
        if (settings, token) == self._chat_from:
            return
        self._chat_from = (settings, token)
        if self.chat is not None:
            await self.chat.stop()
            self.chat = None
        if settings is not None and token is not None:
            self.chat = Chat(self.hass, settings, token, self._outbox)
            self.chat.start(self._heard)
        elif settings is None and self._last_good is not None:
            self._outbox.clear()

    def _complain(self, topic: str, text: str) -> None:
        _LOGGER.error("%s", text)
        persistent_notification.async_create(
            self.hass, text, "walle home", f"{DOMAIN}_{topic}"
        )

    def _fine(self, topic: str) -> None:
        persistent_notification.async_dismiss(self.hass, f"{DOMAIN}_{topic}")


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/units"})
@callback
def _list_units(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    message: dict[str, Any],
) -> None:
    found = [dataclasses.asdict(unit) for unit in devices.units(hass)]
    connection.send_result(message["id"], found)


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/hello"})
@websocket_api.async_response
async def _say_hello(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    message: dict[str, Any],
) -> None:
    home = hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data
    try:
        await home.hello()
    except TimeoutError:
        connection.send_error(message["id"], "no_chat", "no answer")
    except (rulebook.PolicyError, aiohttp.ClientError) as err:
        connection.send_error(message["id"], "no_chat", str(err))
    else:
        connection.send_result(message["id"])


def _why(name: str, err: Exception) -> str:
    known = isinstance(err, rulebook.PolicyError)
    return f"{name}: {err if known else type(err).__name__}"


def _there(name: str, text: bytes | None) -> str:
    if text is None:
        raise rulebook.PolicyError("it is missing")
    return text.decode("utf-8")


def _read(folder: Path) -> tuple[bytes | None, bytes | None]:
    texts: list[bytes | None] = []
    for name in ("policy.yml", "secrets.yml"):
        try:
            texts.append((folder / name).read_bytes())
        except OSError:
            texts.append(None)
    return texts[0], texts[1]


def _secrets(text: str) -> tuple[str, str | None]:
    try:
        values = yaml.safe_load(text)
    except yaml.YAMLError as err:
        raise rulebook.PolicyError("it is no valid YAML") from err
    if not isinstance(values, dict) or values.keys() != {"walle", "matrix"}:
        raise rulebook.PolicyError("it needs exactly walle and matrix")
    walle, matrix = values["walle"], values["matrix"]
    if not isinstance(walle, str) or not SHA256.fullmatch(walle):
        raise rulebook.PolicyError("walle is no SHA-256 hash")
    if matrix is not None and not isinstance(matrix, str):
        raise rulebook.PolicyError("matrix is no text")
    return walle, matrix
