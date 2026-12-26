from dataclasses import replace
from types import SimpleNamespace

from _common import Inside
from homeassistant.core import CoreState
from homeassistant.helpers import device_registry, entity_registry
from walle_home import guard, policy

FREEZER, KETTLE, FAN = (f"switch.flat_{name}" for name in ("freezer", "kettle", "fan"))
NIGHT = ("00:00", "23:59")


class Sockets(Inside):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        entry = SimpleNamespace(
            entry_id="1", subentries={}, domain="flat", disabled_by=None
        )
        self.hass.config_entries = SimpleNamespace(async_get_entry=lambda _id: entry)
        self.orders: list[tuple[str, str]] = []
        for domain in ("switch", "light", "siren"):
            for service in ("turn_on", "turn_off"):
                self.hass.services.async_register(domain, service, self.ordered)
        self.hass.states.async_set("siren.siren", "off")
        self.guard = self.home._guard

    async def ordered(self, call: object) -> None:
        self.orders.append((call.domain, call.service))

    def add(self, name: str) -> None:
        device = device_registry.async_get(self.hass).async_get_or_create(
            config_entry_id="1", identifiers={("flat", name)}, name=name
        )
        entity_registry.async_get(self.hass).async_get_or_create(
            "switch",
            "flat",
            name,
            device_id=device.id,
            suggested_object_id=f"flat_{name}",
        )

    def rules(self, **lines: tuple[str, str | None]) -> None:
        people, night = self.home._last_good.chat, self.home._last_good.quiet
        self.home.policy = self.home._last_good = policy.Policy(
            {"lamps": True, "sockets": True},
            people,
            night,
            {
                f"flat:{name}": policy.Entry(name, "cellar", rule, "", None, kept)
                for name, (rule, kept) in lines.items()
            },
        )

    async def restarted(self) -> None:
        self.home._guard.stop()
        self.home._guard = guard.Guard(self.home)
        await self.home._guard.start()
        self.addCleanup(self.home._guard.stop)


class Freezer(Sockets):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.add("freezer")
        self.rules(freezer=(policy.ASK, policy.MUST_BE_ON))
        await self.shows(FREEZER, "on")
        await self.guard.start()
        self.addCleanup(self.guard.stop)

    async def test_a_freezer_without_power_brings_two_messages(self) -> None:
        self.assertEqual(await self.later(30), [])
        for lost in ("off", "unavailable", None):
            with self.subTest(lost):
                await self.shows(FREEZER, lost)
                self.assertEqual(await self.later(3), [])
                self.assertEqual(len(await self.later(3)), 1)
                self.assertEqual(await self.later(600), [])
                await self.shows(FREEZER, "on")
                self.assertEqual(len(await self.later(30)), 1)

    async def test_at_night_there_is_a_message_and_no_noise(self) -> None:
        plain = self.home._last_good
        for night, noise in ((NIGHT, False), (plain.quiet, True)):
            with self.subTest(noise=noise):
                self.home._last_good = replace(plain, quiet=night)
                await self.shows(FREEZER, "off")
                self.assertEqual(len(await self.later(6)), 1)
                self.assertEqual(("siren", "turn_on") in self.orders, noise)
                await self.shows(FREEZER, "on")
                self.assertEqual(len(await self.later(6)), 1)

    async def test_a_restart_neither_repeats_the_message_nor_forgets_the_end(
        self,
    ) -> None:
        await self.shows(FREEZER, "off")
        self.assertEqual(len(await self.later(6)), 1)
        await self.restarted()
        self.assertEqual(await self.later(30), [])
        await self.restarted()
        await self.shows(FREEZER, "on")
        self.assertEqual(len(await self.later(30)), 1)

    async def test_a_start_without_rules_does_not_forget_the_end(self) -> None:
        good = self.home._last_good
        await self.shows(FREEZER, "off")
        self.assertEqual(len(await self.later(6)), 1)
        self.home.policy = self.home._last_good = None
        await self.restarted()
        self.assertEqual(await self.later(10), [])
        self.home.policy = self.home._last_good = good
        self.assertEqual(await self.later(10), [])
        await self.shows(FREEZER, "on")
        self.assertEqual(len(await self.later(10)), 1)

    async def test_the_guard_switches_no_socket(self) -> None:
        await self.shows(FREEZER, "off")
        await self.later(30)
        self.assertNotIn("switch", {domain for domain, _ in self.orders})

    async def test_people_find_a_hidden_freezer_and_walle_learns_no_name(self) -> None:
        self.rules(freezer=(policy.NEVER, policy.MUST_BE_ON))
        await self.shows(FREEZER, "off")
        [told] = await self.later(6)
        self.assertIn("cellar", told)
        self.assertNotIn("freezer", told)


class Kettle(Sockets):
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.add("kettle")
        self.rules(kettle=(policy.NEVER, None))
        self.hass.set_state(CoreState.running)

    async def comes_back(self, state: str) -> None:
        await self.shows(KETTLE, "unavailable")
        await self.later(10)
        await self.shows(KETTLE, state)

    async def begins(self, state: str) -> None:
        await self.shows(KETTLE, state)
        await self.guard.start()
        self.addCleanup(self.guard.stop)
        await self.later(10)

    async def test_a_kettle_that_comes_back_on_is_told_once_and_not_switched(
        self,
    ) -> None:
        await self.begins("off")
        await self.comes_back("on")
        [told] = await self.later(5)
        self.assertIn("cellar", told)
        self.assertNotIn("kettle", told)
        self.assertEqual(await self.later(3000), [])
        await self.comes_back("on")
        self.assertEqual(await self.later(30), [])
        self.assertNotIn("switch", {domain for domain, _ in self.orders})

    async def test_it_is_told_again_after_somebody_switched_it_off(self) -> None:
        await self.begins("off")
        await self.comes_back("on")
        self.assertEqual(len(await self.later(5)), 1)
        await self.shows(KETTLE, "off")
        self.assertEqual(await self.later(11), [])
        await self.comes_back("on")
        self.assertEqual(len(await self.later(5)), 1)

    async def test_a_kettle_that_comes_and_goes_brings_no_flood(self) -> None:
        await self.begins("off")
        told = []
        for _ in range(50):
            for state in ("unavailable", "on", "off"):
                await self.shows(KETTLE, state)
                told += await self.later(3)
        self.assertEqual(len(told), 1)

    async def test_a_short_break_of_a_kettle_that_runs_is_no_news(self) -> None:
        await self.begins("off")
        await self.shows(KETTLE, "on")
        await self.shows(KETTLE, "unavailable")
        await self.shows(KETTLE, "on")
        self.assertEqual(await self.later(30), [])

    async def test_a_late_report_after_the_power_came_back_counts(self) -> None:
        await self.begins("off")
        await self.comes_back("off")
        self.assertEqual(await self.later(2), [])
        await self.shows(KETTLE, "on")
        self.assertEqual(len(await self.later(5)), 1)

    async def test_the_pi_itself_was_without_power(self) -> None:
        await self.shows(KETTLE, "on")
        await self.guard.start()
        self.assertEqual(len(await self.later(5)), 1)
        await self.restarted()
        self.assertEqual(await self.later(30), [])
        await self.shows(KETTLE, "off")
        self.assertEqual(await self.later(5), [])
        await self.restarted()
        self.assertEqual(await self.later(30), [])

    async def test_a_hand_that_switches_it_on_is_no_power_cut(self) -> None:
        await self.begins("off")
        await self.shows(KETTLE, "on")
        self.assertEqual(await self.later(30), [])
        await self.comes_back("off")
        self.assertEqual(await self.later(10), [])
        await self.shows(KETTLE, "on")
        self.assertEqual(await self.later(30), [])

    async def test_a_kettle_paired_just_now_did_not_come_back(self) -> None:
        self.rules(heater=(policy.NEVER, None))
        await self.guard.start()
        self.addCleanup(self.guard.stop)
        await self.later(10)
        self.add("heater")
        await self.shows("switch.flat_heater", "on")
        self.assertEqual(await self.later(30), [])

    async def test_a_device_that_ran_all_the_time_did_not_come_back(self) -> None:
        self.add("fan")
        self.rules(fan=(policy.ASK, None))
        await self.begins("off")
        await self.shows(FAN, "on")
        await self.later(10)
        self.rules(fan=(policy.NEVER, None))
        self.assertEqual(await self.later(30), [])

    async def test_without_rules_nobody_knows_what_should_not_run(self) -> None:
        self.home.policy = self.home._last_good = None
        await self.shows(KETTLE, "on")
        await self.guard.start()
        self.addCleanup(self.guard.stop)
        self.assertEqual(await self.later(30), [])

    async def test_a_clock_that_is_set_hides_no_kettle(self) -> None:
        await self.begins("off")
        await self.comes_back("off")
        self.clock.ahead += 5 * 60 * 60
        await self.shows(KETTLE, "on")
        self.assertEqual(len(await self.later(5)), 1)

    async def test_the_chat_does_not_tell_where_a_lock_is(self) -> None:
        for name, makers in (("door", None), ("bertha", "Garage Door Opener")):
            with self.subTest(name):
                self.add(name)
                registry = device_registry.async_get(self.hass)
                [device] = [d for d in registry.devices.values() if d.name == name]
                registry.async_update_device(device.id, name=makers or name, name_by_user=name)
                self.rules(**{name: (policy.NEVER, policy.MUST_BE_ON)})
                await self.shows(f"switch.flat_{name}", "off")
                await self.restarted()
                [told] = await self.later(10)
                await self.shows(f"switch.flat_{name}", "on")
                [over] = await self.later(10)
                self.assertNotEqual(told, over)
                for word in ("door", "bertha", "cellar"):
                    self.assertNotIn(word, (told + over).casefold())
                await self.shows(f"switch.flat_{name}", "off")

    async def test_only_a_device_on_never_is_told(self) -> None:
        self.add("fan")
        self.rules(fan=(policy.ASK, None), kettle=(policy.NEVER, policy.MUST_BE_ON))
        await self.begins("on")
        for name in (FAN, KETTLE):
            await self.shows(name, "unavailable")
            await self.shows(name, "on")
        self.assertEqual(await self.later(30), [])

    async def test_at_night_it_is_told_without_noise(self) -> None:
        await self.begins("off")
        self.home._last_good = replace(self.home._last_good, quiet=NIGHT)
        await self.comes_back("on")
        self.assertEqual(len(await self.later(5)), 1)
        self.assertNotIn(("siren", "turn_on"), self.orders)
