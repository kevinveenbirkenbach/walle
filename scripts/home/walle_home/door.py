from __future__ import annotations

import hashlib
import hmac
import logging
from typing import TYPE_CHECKING

from aiohttp import web
from homeassistant.helpers.http import KEY_HASS

from . import DOMAIN

if TYPE_CHECKING:
    from .home import Home

PORT = 8092
LARGEST = 64 * 1024
_LOGGER = logging.getLogger(__name__)


class Door:
    def __init__(self, home: Home) -> None:
        """
        Args:
            home: gives the hash of the token and Home Assistant.
        """
        self._home = home
        self._runner: web.AppRunner | None = None

    async def start(self) -> None:
        app = web.Application(client_max_size=LARGEST)
        app[KEY_HASS] = self._home.hass
        app.router.add_post("/mcp", self._post)
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        await web.TCPSite(self._runner, "0.0.0.0", PORT).start()  # noqa: S104

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()

    async def _post(self, request: web.Request) -> web.StreamResponse:
        kind, _, token = request.headers.get("Authorization", "").partition(" ")
        given = hashlib.sha256(token.encode()).hexdigest()
        known = self._home.token_hash
        if (
            kind != "Bearer"
            or known is None
            or not hmac.compare_digest(given.encode(), known.encode())
        ):
            return web.Response(status=401, text="wrong or missing token")
        from homeassistant.components.mcp_server.http import (  # noqa: PLC0415
            ModelContextProtocolStreamableView,
            async_get_config_entry,
        )

        served = async_get_config_entry(self._home.hass).data["llm_hass_api"]
        if served != [DOMAIN]:
            _LOGGER.error("the MCP server entry serves %s; it must serve us", served)
            return web.Response(status=503, text="the MCP server is not set up for me")
        return await ModelContextProtocolStreamableView().post(request)
