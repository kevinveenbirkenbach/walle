from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import time
from contextvars import ContextVar
from typing import TYPE_CHECKING, override

from aiohttp import web
from homeassistant.helpers.http import KEY_HASS

from . import DOMAIN

if TYPE_CHECKING:
    from .home import Home

PORT = 8092
LARGEST = 64 * 1024
MOST_OPEN = 8
WAITING_LINE = 16
AT_ONCE, PER_SECOND = 60.0, 2.0
LOGGED_AT_ONCE, LONGEST_LOGGED = 30.0, 500
_LOGGER = logging.getLogger(__name__)
_WIRE = logging.getLogger(f"{__name__}.wire")
_WIRE.setLevel(logging.CRITICAL)
_ASKED: ContextVar[bool] = ContextVar("walle_home asked", default=False)


class _Budget:
    def __init__(self, at_once: float, per_second: float) -> None:
        """
        Args:
            at_once: how many may come in one moment.
            per_second: how many come back every second.
        """
        self._most, self._per_second = at_once, per_second
        self._left, self._at = at_once, time.monotonic()

    def take(self) -> bool:
        now = time.monotonic()
        back = (now - self._at) * self._per_second
        self._left, self._at = min(self._most, self._left + back), now
        if self._left < 1:
            return False
        self._left -= 1
        return True


class _Short(logging.Filter):
    def __init__(self) -> None:
        super().__init__()
        self._budget = _Budget(LOGGED_AT_ONCE, LOGGED_AT_ONCE / 3600)

    @override
    def filter(self, record: logging.LogRecord) -> bool:
        if not _ASKED.get():
            return True
        if not self._budget.take():
            return False
        record.msg, record.args = record.getMessage()[:LONGEST_LOGGED], None
        record.exc_info = record.exc_text = record.stack_info = None
        return True


class _Full(asyncio.Protocol):
    @override
    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        transport.abort()


class Door:
    def __init__(self, home: Home) -> None:
        """
        Args:
            home: gives the hash of the token and Home Assistant.
        """
        self._home = home
        self._runner: web.AppRunner | None = None
        self._listening: asyncio.Server | None = None
        self._budget = _Budget(AT_ONCE, PER_SECOND)
        self._short = _Short()

    async def start(self) -> None:
        for handler in logging.root.handlers:
            handler.addFilter(self._short)
        app = web.Application(client_max_size=LARGEST)
        app[KEY_HASS] = self._home.hass
        app.router.add_post("/mcp", self._post)
        self._runner = web.AppRunner(app, access_log=None, logger=_WIRE)
        await self._runner.setup()
        self._listening = await asyncio.get_running_loop().create_server(
            self._welcome,
            "0.0.0.0",  # noqa: S104
            PORT,
            backlog=WAITING_LINE,
        )

    async def stop(self) -> None:
        for handler in logging.root.handlers:
            handler.removeFilter(self._short)
        if self._listening is not None:
            self._listening.close()
        if self._runner is not None:
            await self._runner.cleanup()

    def _welcome(self) -> asyncio.BaseProtocol:
        server = self._runner.server
        return _Full() if len(server.connections) >= MOST_OPEN else server()

    def _knows(self, header: str) -> bool:
        kind, _, token = header.partition(" ")
        given = hashlib.sha256(token.encode("utf-8", "surrogateescape")).hexdigest()
        known = self._home.token_hash
        return (
            kind == "Bearer"
            and known is not None
            and hmac.compare_digest(given.encode(), known.encode())
        )

    async def _post(self, request: web.Request) -> web.StreamResponse:
        _ASKED.set(True)
        if not self._budget.take():
            return web.Response(status=429, text="too many requests, wait a little")
        if not self._knows(request.headers.get("Authorization", "")):
            return web.Response(status=401, text="wrong or missing token")
        from homeassistant.components.mcp_server.http import (  # noqa: PLC0415
            ModelContextProtocolStreamableView,
            async_get_config_entry,
        )

        served = async_get_config_entry(self._home.hass).data["llm_hass_api"]
        if served != [DOMAIN]:
            _LOGGER.error("the MCP server entry serves %s; it must serve us", served)
            return web.Response(status=503, text="the MCP server is not set up for me")
        try:
            return await ModelContextProtocolStreamableView().post(request)
        except web.HTTPException:
            raise
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("a request could not be handled: %s", type(err).__name__)
            return web.Response(status=400, text="this request cannot be handled")
