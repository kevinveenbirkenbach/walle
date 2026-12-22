import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, "/part")

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry, device_registry, entity_registry
from walle_home import ask, guard, policy
from walle_home import home as whole
from walle_home.things import Thing, Unit

RESIDENT = "@resident:chat"
MINUTE = 60
SMOKE, SIREN = "binary_sensor.smoke", "siren.siren"


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def time(self) -> float:
        return self.now


class Chat:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def say(self, text: str, until: float | None) -> None:
        self.lines.append(text)


class Inside(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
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
        self.home.chat = self.chat = Chat()
        people = policy.Chat("https://chat", "!flat:chat", "@walle:chat", {RESIDENT})
        self.home.policy = self.home._last_good = policy.Policy(
            {"lamps": True, "sockets": True}, people, ("00:00", "00:00"), {}
        )

    async def asyncTearDown(self) -> None:
        await self.hass.async_stop(force=True)

    async def says(self, text: str, sender: str = RESIDENT) -> None:
        await self.home._heard(sender, text)
        await self.hass.async_block_till_done()


class Questions(Inside):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.fan = self.socket("fan")
        self.switched: list[tuple[str, str]] = []

        async def switch(_hass: object, entity_id: str, action: str) -> dict:
            self.switched.append((entity_id, action))
            return {"result": "done", "state": action}

        for owner, name, new in (
            (ask.devices, "switch", switch),
            (self.home, "find_key", lambda _key: self.fan),
        ):
            patch = mock.patch.object(owner, name, new)
            patch.start()
            self.addCleanup(patch.stop)

    def socket(self, name: str) -> Thing:
        unit = Unit(name, name, "socket", False, f"switch.{name}", {}, None, None)
        return Thing(unit, "office", name, policy.ASK)

    def begin(self) -> tuple[str, str]:
        answer = self.home.asks.ask(self.fan, "on")
        self.assertEqual(answer["result"], "waiting")
        return answer["request"], self.home.asks._requests[answer["request"]].code

    def result(self, number: str) -> str:
        return self.home.asks.check(number)["result"]

    async def test_a_no_holds_for_ten_minutes(self) -> None:
        number, code = self.begin()
        await self.says(f"no {code}")
        self.assertEqual(self.result(number), "no")
        self.assertEqual(self.home.asks.ask(self.fan, "on")["result"], "refused")
        self.clock.now += 10 * MINUTE
        self.begin()
        self.assertEqual(self.switched, [])

    async def test_no_answer_and_a_late_yes_switch_nothing(self) -> None:
        number, code = self.begin()
        self.clock.now += 5 * MINUTE
        self.assertEqual(self.result(number), "expired")
        await self.says(f"yes {code}")
        self.assertEqual(self.result(number), "expired")
        self.assertEqual(self.switched, [])

    async def test_a_wrong_number_and_a_bare_yes_switch_nothing(self) -> None:
        number, code = self.begin()
        for text in ("yes", f"yes {(int(code) + 1) % 10000:04d}", f"oh yes {code}"):
            await self.says(text)
        self.assertEqual((self.result(number), self.switched), ("waiting", []))
        await self.says(f"Yes {code}")
        self.assertEqual(self.switched, [("switch.fan", "on")])
        await self.says(f"yes {code}")
        self.assertEqual(len(self.switched), 1)

    async def test_walle_cannot_flood_the_residents(self) -> None:
        for name in ("one", "two", "three"):
            self.fan = self.socket(name)
            self.begin()
        fourth = self.home.asks.ask(self.socket("four"), "on")
        again = self.home.asks.ask(self.fan, "off")
        self.assertEqual((fourth["result"], again["result"]), ("refused", "refused"))
        self.assertEqual(len(self.chat.lines), 3)


class Alarms(Inside):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.calls: list[str] = []

        async def ring(call: object) -> None:
            self.calls.append(call.service)

        for service in ("turn_on", "turn_off"):
            self.hass.services.async_register("siren", service, ring)
        self.hass.states.async_set(SIREN, "off")
        self.guard = self.home._guard
        await self.guard.start()
        self.addCleanup(self.guard.stop)
        await self.smoke("off")

    async def smoke(self, state: str) -> list[str]:
        return await self.after(
            lambda: self.hass.states.async_set(SMOKE, state, {"device_class": "smoke"})
        )

    async def after(self, action: object) -> list[str]:
        self.calls.clear()
        action()
        await self.hass.async_block_till_done()
        return list(self.calls)

    async def later(self, minutes: float) -> list[str]:
        self.clock.now += minutes * MINUTE
        return await self.after(lambda: self.guard._again(None))

    async def test_quiet_holds_for_ten_minutes_and_a_new_alarm_ends_it(self) -> None:
        self.assertEqual(await self.smoke("on"), ["turn_on"])
        await self.says("quiet", "@walle:chat")
        self.assertEqual(await self.later(1), ["turn_on"])
        await self.says("Quiet!")
        self.assertEqual(await self.later(9), [])
        self.assertEqual(await self.later(1), ["turn_on"])
        await self.says("quiet")
        await self.smoke("off")
        self.assertEqual(await self.smoke("on"), ["turn_on"])

    async def test_over_holds_until_the_sensor_was_calm_once(self) -> None:
        await self.smoke("on")
        await self.says("over", "@stranger:chat")
        self.assertEqual(await self.later(1), ["turn_on"])
        await self.says("over")
        self.assertEqual(await self.later(60), [])
        await self.smoke("unavailable")
        self.assertEqual(await self.smoke("on"), [])
        await self.smoke("off")
        self.assertEqual(await self.smoke("on"), ["turn_on"])

    async def test_a_restart_does_not_forget_what_is_over(self) -> None:
        await self.smoke("on")
        await self.says("over")
        again = guard.Guard(self.home)
        self.calls.clear()
        await again.start()
        self.addCleanup(again.stop)
        await self.hass.async_block_till_done()
        self.assertEqual(self.calls, [])

    async def test_a_detector_that_dies_in_its_alarm_rings_ten_minutes_more(
        self,
    ) -> None:
        await self.smoke("on")
        self.assertEqual(await self.smoke("unavailable"), [])
        self.assertEqual(await self.later(9), ["turn_on"])
        self.assertEqual(await self.later(1), ["turn_off"])
        self.assertEqual(await self.later(60), [])
        self.assertIn("broke off", self.chat.lines[-1])

    async def test_no_siren_is_told(self) -> None:
        self.hass.states.async_remove(SIREN)
        entry = entity_registry.async_get(self.hass).async_get_or_create(
            "binary_sensor", "flat", "smoke", original_device_class="smoke"
        )
        self.assertIsNotNone(entry)
        self.chat.lines.clear()
        self.clock.now += 11 * MINUTE
        await self.guard._check(None)
        self.assertTrue(any("no siren" in line for line in self.chat.lines))


if __name__ == "__main__":
    unittest.main()
