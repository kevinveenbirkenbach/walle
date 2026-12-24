import logging
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, "/part")

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry, device_registry, entity_registry
from walle_home import ask, guard, policy
from walle_home import home as whole

RESIDENT = "@resident:chat"
MINUTE = 60
SMOKE, SIREN = "binary_sensor.smoke", "siren.siren"


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0
        self.ahead = 0.0

    def time(self) -> float:
        return self.now + self.ahead

    def monotonic(self) -> float:
        return self.now


class Paper:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def say(self, text: str, until: float | None) -> str:
        self.lines.append(text)
        return str(len(self.lines))

    async def stop(self) -> None:
        self.lines.clear()


class Inside(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.hass = HomeAssistant(folder.name)
        device_registry.async_setup(self.hass)
        for registry in (area_registry, device_registry, entity_registry):
            await registry.async_load(self.hass)
        self.clock = Clock()
        for part in (ask, guard):
            patch = mock.patch.object(part, "time", self.clock)
            patch.start()
            self.addCleanup(patch.stop)
        self.home = whole.Home(self.hass)
        self.home.chat = self.chat = Paper()
        people = policy.Chat("https://chat", "!flat:chat", "@walle:chat", {RESIDENT})
        self.home.policy = self.home._last_good = policy.Policy(
            {"lamps": True, "sockets": True}, people, ("00:00", "00:00"), {}
        )

    async def asyncTearDown(self) -> None:
        await self.hass.async_stop(force=True)

    async def writes(self, sender: str, text: str, line: str | None) -> None:
        await self.home._heard(sender, text, line)
        await self.hass.async_block_till_done()

    async def says(self, text: str, line: str | None = None) -> None:
        await self.writes(RESIDENT, text, line)

    def written(self) -> list[str]:
        return self.home._outbox.texts()
