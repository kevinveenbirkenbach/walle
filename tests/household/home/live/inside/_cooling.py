from dataclasses import replace

from _sockets import Sockets
from homeassistant.helpers import device_registry, entity_registry
from walle_home import policy, tools

PLUG, POWER = "switch.flat_projector", "sensor.flat_power"


class Projector(Sockets):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.add("projector")
        self.measured("projector")
        self.owned(policy.ALONE, 5)
        await self.shows(PLUG, "on")

    def owned(self, rule: str, standby: float | None) -> None:
        self.rules(projector=(rule, None))
        lines = self.home.policy.devices
        for key, line in lines.items():
            lines[key] = replace(
                line, plugged_in="projector", hot=False, standby=standby
            )

    def measured(self, name: str) -> None:
        [device] = [
            device
            for device in device_registry.async_get(self.hass).devices.values()
            if device.name == name
        ]
        entity_registry.async_get(self.hass).async_get_or_create(
            "sensor",
            "flat",
            "power",
            device_id=device.id,
            original_device_class="power",
            suggested_object_id="flat_power",
        )

    def draws(self, power: str, measure: str | None) -> None:
        self.hass.states.async_set(POWER, power, {"unit_of_measurement": measure})

    async def order(self, action: str) -> dict:
        place = {"room": "cellar", "device": "projector", "action": action}
        tool = tools.SwitchDevice(self.home)
        return await tool.answer(self.home.policy, place)

    async def yes(self, answer: dict) -> None:
        self.assertEqual(answer["result"], "waiting")
        self.assertEqual(self.orders, [])
        await self.says("yes", self.home.asks._requests[answer["request"]].line)

    async def test_the_power_of_a_hot_projector_is_not_cut(self) -> None:
        for rule in (policy.ALONE, policy.ASK):
            for power, measure in (("240", "W"), ("0.24", "kW"), ("5.1", "W")):
                with self.subTest(rule=rule, power=power):
                    self.owned(rule, 5)
                    self.draws(power, measure)
                    answer = await self.order("off")
                    self.assertEqual(answer["result"], "refused")
                    self.assertTrue(answer["reason"])
        self.assertEqual((self.chat.lines, self.orders), ([], []))

    async def test_a_cold_projector_loses_its_power_after_a_yes(self) -> None:
        self.draws("5", "W")
        await self.yes(await self.order("off"))
        self.assertEqual(self.orders, [("switch", "turn_off")])

    async def test_an_open_question_hides_whether_the_projector_runs(self) -> None:
        self.draws("3", "W")
        await self.order("off")
        cold = await self.order("off")
        self.draws("240", "W")
        self.assertEqual(await self.order("off"), cold)

    async def test_a_yes_does_not_cut_what_got_hot_in_the_meantime(self) -> None:
        self.draws("3", "W")
        answer = await self.order("off")
        self.draws("240", "W")
        await self.yes(answer)
        self.assertEqual(self.orders, [])
        late = self.home.asks.check(answer["request"])
        self.assertEqual(late["result"], "refused")
        self.draws("3", "W")
        self.assertEqual((await self.order("off"))["result"], "waiting")

    async def test_without_a_reading_a_resident_is_asked(self) -> None:
        for power, measure in (
            ("unavailable", None),
            ("unknown", "W"),
            ("nan", "W"),
            ("240", None),
        ):
            with self.subTest(power=power, measure=measure):
                self.draws(power, measure)
                self.home.asks = type(self.home.asks)(self.home)
                self.assertEqual((await self.order("off"))["result"], "waiting")
        self.assertEqual(self.orders, [])

    async def test_without_the_number_in_the_policy_a_resident_is_asked(self) -> None:
        self.owned(policy.ALONE, None)
        self.draws("240", "W")
        await self.yes(await self.order("off"))
        self.assertEqual(self.orders, [("switch", "turn_off")])

    async def test_a_reading_that_two_sockets_share_says_nothing(self) -> None:
        [device] = device_registry.async_get(self.hass).devices.values()
        entity_registry.async_get(self.hass).async_get_or_create(
            "switch", "flat", "second", device_id=device.id
        )
        self.draws("240", "W")
        self.assertEqual((await self.order("off"))["result"], "waiting")

    async def test_switching_on_needs_no_reading(self) -> None:
        self.draws("240", "W")
        await self.order("on")
        self.assertEqual(self.orders, [("switch", "turn_on")])
