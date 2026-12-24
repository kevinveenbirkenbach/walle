from __future__ import annotations

from typing import TYPE_CHECKING, Any, override

import voluptuous as vol
from homeassistant.helpers import llm

from . import DOMAIN
from . import policy as rulebook
from . import things as devices
from .ask import may_switch

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .home import Home

PROMPT = (
    "These tools show and switch the devices that the owner allows. "
    "A result of done is the state the device itself reported. "
    "A result of waiting means that nothing has been switched yet."
)
OFF_WAITS = "on alone, off ask"
NO_POLICY = {
    "result": "refused",
    "reason": "the policy file is missing or wrong; only the owner can repair it",
}


class _Tool(llm.Tool):
    def __init__(self, home: Home) -> None:
        """
        Args:
            home: gives the policy, the questions and Home Assistant.
        """
        self._home = home

    @override
    async def async_call(
        self,
        hass: HomeAssistant,
        tool_input: llm.ToolInput,
        llm_context: llm.LLMContext,
    ) -> dict[str, Any]:
        values = self.parameters(tool_input.tool_args)
        if self._home.policy is None:
            return NO_POLICY
        return await self.answer(self._home.policy, values)

    async def answer(
        self, policy: rulebook.Policy, values: dict[str, str]
    ) -> dict[str, Any]:
        raise NotImplementedError


class ListDevices(_Tool):
    name = "ListDevices"
    description = "Lists the devices with room, name, real state and what is allowed."

    @override
    async def answer(
        self, policy: rulebook.Policy, values: dict[str, str]
    ) -> dict[str, Any]:
        shown = [self._row(policy, thing) for thing in self._home.visible()]
        return {"devices": sorted(shown, key=lambda row: (row["room"], row["device"]))}

    def _row(self, policy: rulebook.Policy, thing: devices.Thing) -> dict[str, Any]:
        row = {"room": thing.room, "device": thing.name, "kind": thing.unit.kind}
        hass = self._home.hass
        if thing.unit.switch is None:
            if thing.rule != rulebook.ALONE:
                return row | {"may": "not read"}
            values = {
                kind: devices.state_of(hass, entity)
                for kind, entity in sorted(thing.unit.readings.items())
            }
            return row | {"may": "read", "state": values}
        may = OFF_WAITS if thing.waits("off") and not thing.waits("on") else thing.rule
        if not may_switch(policy, thing):
            may = "not yet"
        return row | {"may": may, "state": devices.state_of(hass, thing.unit.switch)}


class SwitchDevice(_Tool):
    name = "SwitchDevice"
    description = (
        "Switches one device on or off and answers with its real state. "
        "Take room and device exactly as ListDevices shows them."
    )
    parameters = vol.Schema(
        {
            vol.Required("room"): str,
            vol.Required("device"): str,
            vol.Required("action"): vol.In(["on", "off"]),
        }
    )

    @override
    async def answer(
        self, policy: rulebook.Policy, values: dict[str, str]
    ) -> dict[str, Any]:
        thing = self._home.find(values["room"], values["device"])
        if thing is None:
            return {"result": "unknown device"}
        if thing.unit.switch is None:
            return {"result": "refused", "reason": "this device cannot be switched"}
        if not may_switch(policy, thing):
            return {
                "result": "refused",
                "reason": f"the owner has not switched on {thing.unit.kind}s yet",
            }
        if thing.waits(values["action"]):
            return self._home.asks.ask(thing, values["action"])
        return await devices.switch(
            self._home.hass, thing.unit.switch, values["action"]
        )


class CheckRequest(_Tool):
    name = "CheckRequest"
    description = "Tells what became of a request that was waiting for a resident."
    parameters = vol.Schema({vol.Required("request"): str})

    @override
    async def answer(
        self, policy: rulebook.Policy, values: dict[str, str]
    ) -> dict[str, Any]:
        return self._home.asks.check(values["request"])


class WalleAPI(llm.API):
    def __init__(self, home: Home) -> None:
        """
        Args:
            home: gives the policy, the questions and Home Assistant.
        """
        super().__init__(hass=home.hass, id=DOMAIN, name="walle home")
        self._tools = [ListDevices(home), SwitchDevice(home), CheckRequest(home)]

    @override
    async def async_get_api_instance(
        self, llm_context: llm.LLMContext
    ) -> llm.APIInstance:
        return llm.APIInstance(self, PROMPT, llm_context, self._tools)
