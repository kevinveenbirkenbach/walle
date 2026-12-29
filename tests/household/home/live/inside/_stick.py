from types import SimpleNamespace
from unittest import mock

from _common import MINUTE, Inside
from homeassistant.helpers import device_registry, entity_registry
from walle_home import guard, policy

HOUR = 60
DETECTORS = ("smoke", "leak", "gas")
KINDS = {"smoke": "smoke", "leak": "moisture", "gas": "gas", "fire": "smoke"}
MEASURES = {"binary_sensor": KINDS, "sensor": {"tap": "volume_flow_rate"}}


class Stick(Inside):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.hass.config_entries = SimpleNamespace(async_get_entry=self.entry)
        self.names: dict[str, str] = {}
        for name in DETECTORS:
            self.add(name, "stick")
        self.add("siren", "stick")
        await self.show("off")
        self.guard = self.home._guard
        await self.guard.start()
        self.addCleanup(self.guard.stop)

    def entry(self, number: str) -> SimpleNamespace:
        return SimpleNamespace(
            entry_id=number,
            subentries={},
            domain="flat",
            disabled_by=None,
            pref_disable_new_entities=False,
        )

    def add(self, name: str, way: str) -> None:
        self.hang("binary_sensor" if name in KINDS else "siren", name, way)

    def hang(self, domain: str, name: str, way: str) -> None:
        device = device_registry.async_get(self.hass).async_get_or_create(
            config_entry_id=way, identifiers={("flat", name)}, name=name
        )
        entity = entity_registry.async_get(self.hass).async_get_or_create(
            domain,
            "flat",
            f"{way} {name}",
            config_entry=self.entry(way),
            device_id=device.id,
            original_device_class=MEASURES[domain][name] if domain in MEASURES else None,
        )
        self.names[f"{domain} {name}" if name in self.names else name] = (
            entity.entity_id
        )

    async def show(self, state: str, *names: str) -> None:
        for name in names or self.names:
            await self.shows(self.names[name], state)

    async def test_a_stick_that_is_gone_brings_one_message_with_the_number(
        self,
    ) -> None:
        self.assertEqual(await self.later(30), [])
        await self.show("unavailable")
        self.assertEqual(await self.later(9), [])
        [told] = await self.later(2)
        self.assertIn("3", told)
        self.assertEqual(await self.later(12 * HOUR), [])

    async def test_a_single_deaf_detector_is_told_as_before(self) -> None:
        await self.show("unavailable", "smoke")
        self.assertEqual(await self.later(9), [])
        [told] = await self.later(2)
        self.assertIn("smoke", told)

    async def test_a_detector_that_hangs_alone_on_its_way_is_told_as_before(
        self,
    ) -> None:
        self.add("fire", "hub")
        await self.show("off", "fire")
        await self.show("unavailable", "fire")
        [told] = await self.later(11)
        self.assertIn("fire", told)

    async def test_what_hangs_on_another_way_is_still_told_by_itself(self) -> None:
        self.add("horn", "hub")
        await self.show("off", "horn")
        await self.show("unavailable")
        self.assertEqual(len(await self.later(11)), 2)

    async def test_a_stick_that_comes_back_brings_no_flood(self) -> None:
        await self.show("unavailable")
        self.assertEqual(len(await self.later(30 * HOUR)), 2)
        await self.show("off", "smoke", "siren")
        self.assertEqual(await self.later(5), [])
        await self.show("off", "leak")
        [told] = await self.later(30)
        self.assertIn("gas", told)

    async def test_a_short_break_is_no_news(self) -> None:
        for _ in range(5):
            await self.show("unavailable")
            self.assertEqual(await self.later(8), [])
            await self.show("off")
            self.assertEqual(await self.later(3), [])

    async def test_detectors_stay_deaf_when_something_else_comes_and_goes(self) -> None:
        self.hang("switch", "lamp", "stick")
        for name, away in (("lamp", 1), ("siren", 6)):
            with self.subTest(name):
                await self.show("off")
                await self.later(1)
                await self.show("unavailable")
                told = []
                for _ in range(6):
                    await self.show("off", name)
                    told += await self.later(8 - away)
                    await self.show("unavailable", name)
                    told += await self.later(away)
                for detector in DETECTORS:
                    self.assertTrue(any(detector in line for line in told))

    async def test_a_stick_that_dies_piece_by_piece_is_still_one_message(self) -> None:
        await self.show("unavailable", "smoke", "leak")
        self.assertEqual(await self.later(1), [])
        await self.show("unavailable")
        [told] = await self.later(11)
        self.assertIn("3", told)

    async def test_a_detector_that_was_deaf_before_is_not_forgotten(self) -> None:
        await self.show("unavailable", "gas")
        told = await self.later(6)
        for _ in range(4):
            await self.show("unavailable")
            told += await self.later(2)
            await self.show("off", "smoke", "leak", "siren")
            told += await self.later(6)
        [one] = told
        self.assertIn("gas", one)

    async def test_detectors_that_still_answer_are_not_called_deaf(self) -> None:
        for name in DETECTORS:
            self.hang("device_tracker", name, "router")
        await self.show("unavailable", *(f"device_tracker {one}" for one in DETECTORS))
        self.assertEqual(await self.later(30), [])

    async def test_a_dead_siren_counts_although_its_hub_was_gone_before(self) -> None:
        self.add("horn", "hub")
        self.add("fire", "hub")
        await self.show("off", "horn", "fire")
        await self.show("unavailable", "horn", "fire")
        await self.later(1)
        await self.show("off", "horn", "fire")
        self.assertEqual(await self.later(HOUR), [])
        await self.show("unavailable", "horn")
        self.assertEqual(len(await self.later(HOUR)), 1)
        await self.show("unavailable", *DETECTORS, "siren")
        self.assertEqual(len(await self.later(11)), 2)

    async def test_a_clock_that_is_set_makes_nobody_wait_less_or_more(self) -> None:
        for jump in (5 * HOUR * MINUTE, -5 * HOUR * MINUTE):
            with self.subTest(jump):
                await self.show("off")
                await self.later(1)
                await self.show("unavailable")
                await self.later(1)
                self.clock.ahead += jump
                self.assertEqual(await self.later(8), [])
                self.assertEqual(len(await self.later(3)), 1)

    async def test_a_short_break_each_day_hides_no_silent_detector(self) -> None:
        with mock.patch.object(guard, "last_heard", return_value=self.clock.now):
            told = []
            for _ in range(2):
                told += await self.later(20 * HOUR)
                await self.show("unavailable")
                told += await self.later(2)
                await self.show("off")
        self.assertEqual(sum("smoke" in line for line in told), 1)

    async def test_a_hidden_valve_is_not_called_silent_while_its_stick_is_gone(
        self,
    ) -> None:
        for domain in ("valve", "sensor"):
            self.hang(domain, "tap", "stick")
        line = policy.Entry("tap", "cellar", policy.NEVER, "", None, None)
        people = self.home._last_good.chat
        self.home.policy = self.home._last_good = policy.Policy(
            {}, people, ("0", "0"), {"flat:tap": line}
        )
        await self.show("off")
        self.assertEqual(await self.later(20 * HOUR), [])
        await self.show("unavailable")
        self.assertNotIn(guard.HIDDEN, await self.later(10 * HOUR))
        self.assertIn(guard.HIDDEN, await self.later_without_a_word(5 * HOUR))

    async def later_without_a_word(self, minutes: int) -> list[str]:
        """
        Args:
            minutes: how long the stick is there again and its devices stay silent.

        Returns:
            What was written meanwhile.
        """
        with mock.patch.object(guard, "last_heard", return_value=None):
            await self.show("off")
            return await self.later(minutes)

    async def test_a_stick_that_is_missing_at_the_start_is_told(self) -> None:
        await self.show("unavailable")
        self.home._guard.stop()
        self.guard = self.home._guard = type(self.guard)(self.home)
        await self.guard.start()
        self.addCleanup(self.guard.stop)
        self.assertEqual(len(await self.later(11)), 1)
