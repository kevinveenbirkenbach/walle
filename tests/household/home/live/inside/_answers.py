import asyncio
import functools
import logging
import secrets
from collections.abc import Callable
from unittest import mock

from _common import Inside
from homeassistant.components.switch import SwitchEntity
from homeassistant.core import ServiceCall
from homeassistant.helpers import entity_registry
from homeassistant.helpers.entity_component import EntityComponent
from walle_home import things

LAMP = "light.lamp"


class Socket(SwitchEntity):
    _attr_unique_id = "socket"

    def __init__(self, polled: bool, on: bool, works: bool = False) -> None:
        self._attr_should_poll, self._attr_is_on = polled, on
        self.entity_id, self._works = "switch.socket", works

    async def async_turn_on(self) -> None:
        if self.should_poll:
            self.hass.loop.call_later(0.3, self.next_poll)

    def next_poll(self) -> None:
        self._attr_is_on = self._works or self._attr_is_on
        self.async_write_ha_state()

    async def async_update(self) -> None:
        pass


class Asked(Inside):
    async def test_home_assistant_that_asks_a_dead_socket_is_no_answer(self) -> None:
        for polled in (True, False):
            for on, shown in ((True, ("sent", "unknown")), (False, ("failed", "off"))):
                with self.subTest(polled=polled, on=on):
                    self.assertEqual(await self.told(Socket(polled, on)), shown)

    async def test_a_polled_socket_that_works_is_done(self) -> None:
        works = Socket(polled=True, on=False, works=True)
        self.assertEqual(await self.told(works), ("done", "on"))

    async def told(self, socket: Socket) -> tuple[str, str]:
        part = EntityComponent(logging.getLogger("switch"), "switch", self.hass)
        part.async_register_entity_service("turn_on", None, "async_turn_on")

        async def again(_call: ServiceCall) -> None:
            await socket.async_update_ha_state(True)

        self.hass.services.async_register("homeassistant", "update_entity", again)
        await part.async_add_entities([socket])
        answer = await things.switch(self.hass, socket.entity_id, "on")
        await socket.async_remove(force_remove=True)
        return answer["result"], answer["state"]


class Answers(Inside):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.orders: list[str] = []
        self.assumed, self.slow = False, 0.0
        self.answer: Callable[[str], None] = self.silence
        for service in ("turn_on", "turn_off"):
            self.hass.services.async_register("light", service, self.ordered)
        self.hass.services.async_register("homeassistant", "update_entity", self.again)

    def show(self, state: str) -> None:
        values = {"assumed_state": True} if self.assumed else {}
        self.hass.states.async_set(LAMP, state, values)

    async def again(self, _call: ServiceCall) -> None:
        await asyncio.sleep(self.slow)
        self.show(self.hass.states.get(LAMP).state)

    async def ordered(self, call: ServiceCall) -> None:
        self.orders.append(call.service)
        self.answer(call.service.removeprefix("turn_"))

    def silence(self, _wanted: str) -> None:
        pass

    def soon(self, state: str) -> None:
        self.hass.loop.call_later(0.1, self.show, state)

    async def told(self, state: str, action: str) -> tuple[str, str]:
        self.show(state)
        self.orders.clear()
        answer = await things.switch(self.hass, LAMP, action)
        self.assertEqual(self.orders, [f"turn_{action}"])
        return answer["result"], answer["state"]

    async def test_a_silent_lamp_that_already_looked_right_is_not_done(self) -> None:
        for state in ("on", "off"):
            with self.subTest(state):
                self.assertEqual(await self.told(state, state), ("sent", "unknown"))

    async def test_a_silent_lamp_that_looks_wrong_is_not_done(self) -> None:
        self.assertEqual(await self.told("off", "on"), ("failed", "off"))

    async def test_a_lamp_that_repeats_its_state_has_answered(self) -> None:
        for answer in (self.show, self.soon):
            with self.subTest(answer.__name__):
                self.answer = answer
                self.assertEqual(await self.told("on", "on"), ("done", "on"))
                self.assertEqual(await self.told("off", "on"), ("done", "on"))

    async def test_a_lamp_that_answers_with_the_other_state_is_not_done(self) -> None:
        self.answer = lambda _wanted: self.soon("off")
        self.assertEqual(await self.told("on", "on"), ("failed", "off"))

    async def test_an_answer_counts_while_home_assistant_asks_again(self) -> None:
        self.answer, self.slow = self.soon, 0.3
        self.assertEqual(await self.told("off", "on"), ("done", "on"))

    async def test_an_answer_counts_although_the_question_after_it_fails(self) -> None:
        self.hass.services.async_register(
            "homeassistant", "update_entity", mock.AsyncMock(side_effect=OSError)
        )
        self.answer = self.show
        self.assertEqual(await self.told("off", "on"), ("done", "on"))
        self.answer = self.silence
        self.assertEqual(await self.told("on", "on"), ("sent", "unknown"))

    def expose(self, state: str) -> None:
        known = entity_registry.async_get(self.hass)
        shown = secrets.token_hex(4)
        known.async_update_entity_options(LAMP, "conversation", {"shown": shown})
        self.show(state)

    def rewritten(self, seconds: float, _wanted: str) -> None:
        now = self.hass.states.get(LAMP).state
        self.hass.loop.call_later(seconds, self.expose, now)

    async def test_a_change_in_the_registry_is_no_answer(self) -> None:
        known = entity_registry.async_get(self.hass)
        known.async_get_or_create("light", "flat", "1", suggested_object_id="lamp")
        silent = {"on": ("sent", "unknown"), "off": ("failed", "off")}
        for state, shown in silent.items():
            for seconds in (0, 0.1):
                with self.subTest(state=state, seconds=seconds):
                    self.answer = functools.partial(self.rewritten, seconds)
                    self.assertEqual(await self.told(state, "on"), shown)

    async def test_an_answer_counts_although_the_registry_changed(self) -> None:
        known = entity_registry.async_get(self.hass)
        known.async_get_or_create("light", "flat", "1", suggested_object_id="lamp")
        self.answer = self.expose
        self.assertEqual(await self.told("off", "on"), ("done", "on"))

        def exposed_then_answered(wanted: str) -> None:
            self.expose(wanted)
            self.hass.loop.call_later(0.7, self.show, wanted)

        self.answer = exposed_then_answered
        self.assertEqual(await self.told("on", "on"), ("done", "on"))

    async def test_a_lamp_that_got_lost_is_not_done(self) -> None:
        self.answer = lambda _wanted: self.show("unavailable")
        self.assertEqual(await self.told("on", "on"), ("failed", "not reachable"))

    async def test_an_assumed_state_is_never_done(self) -> None:
        self.assumed, self.answer = True, self.show
        for state in ("on", "off"):
            with self.subTest(state):
                self.assertEqual(await self.told(state, "on"), ("sent", "unknown"))

    async def test_an_order_that_did_not_get_out_was_not_sent(self) -> None:
        self.answer = mock.Mock(side_effect=OSError)
        for self.assumed in (False, True):
            with self.subTest(assumed=self.assumed):
                self.assertEqual(await self.told("on", "on"), ("failed", "unknown"))
