from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import time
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
_LOGGER = logging.getLogger(__name__)
_WIRE = logging.getLogger(f"{__name__}.wire")
_WIRE.setLevel(logging.CRITICAL)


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
        self._left, self._at = AT_ONCE, time.monotonic()

    async def start(self) -> None:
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
        if self._listening is not None:
            self._listening.close()
        if self._runner is not None:
            await self._runner.cleanup()

    def _welcome(self) -> asyncio.BaseProtocol:
        server = self._runner.server
        return _Full() if len(server.connections) >= MOST_OPEN else server()

    def _too_fast(self) -> bool:
        now = time.monotonic()
        self._left = min(AT_ONCE, self._left + (now - self._at) * PER_SECOND)
        self._at = now
        if self._left < 1:
            return True
        self._left -= 1
        return False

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
        if self._too_fast():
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
