import time
from unittest import mock

from _common import MINUTE, SIREN, SMOKE, Inside
from homeassistant.helpers import entity_registry
from walle_home import guard, policy, rules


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
        return await self.sensor(SMOKE, state, "smoke")

    async def sensor(self, entity_id: str, state: str, kind: str) -> list[str]:
        return await self.after(
            lambda: self.hass.states.async_set(entity_id, state, {"device_class": kind})
        )

    def alarm(self) -> str:
        lines = self.home._outbox._lines
        return [line.number for line in lines if guard.HOW in line.text][-1]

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
        await self.writes("@walle:chat", "quiet", self.alarm())
        await self.says("quiet")
        self.assertEqual(await self.later(1), ["turn_on"])
        await self.says("Quiet!", line=self.alarm())
        self.assertEqual(await self.later(9), [])
        self.assertEqual(await self.later(1), ["turn_on"])
        await self.says("quiet", line=self.alarm())
        await self.smoke("off")
        self.assertEqual(await self.smoke("on"), ["turn_on"])

    async def test_over_holds_until_the_sensor_was_calm_once(self) -> None:
        await self.smoke("on")
        await self.writes("@stranger:chat", "over", self.alarm())
        await self.says("over")
        self.assertEqual(await self.later(1), ["turn_on"])
        await self.says("over", line=self.alarm())
        self.assertEqual(await self.later(60), [])
        await self.smoke("unavailable")
        self.assertEqual(await self.smoke("on"), [])
        await self.smoke("off")
        self.assertEqual(await self.smoke("on"), ["turn_on"])

    async def test_a_word_about_one_alarm_leaves_the_other_one_ringing(self) -> None:
        leak = "binary_sensor.leak"
        for word in ("quiet", "over"):
            with self.subTest(word):
                await self.sensor(leak, "on", "moisture")
                water = self.alarm()
                await self.smoke("on")
                self.calls.clear()
                await self.says(word, line=water)
                self.assertNotIn("turn_off", self.calls)
                self.assertEqual(await self.later(1), ["turn_on"])
                self.calls.clear()
                await self.says(word, line=self.alarm())
                self.assertEqual(self.calls, ["turn_off"])
                self.assertEqual(await self.later(1), [])
                await self.sensor(leak, "off", "moisture")
                await self.smoke("off")

    async def test_the_end_of_the_last_loud_alarm_stops_the_noise(self) -> None:
        await self.sensor("binary_sensor.leak", "on", "moisture")
        await self.smoke("on")
        self.calls.clear()
        await self.says("quiet", line=self.alarm())
        self.assertEqual(self.calls, [])
        self.assertEqual(
            await self.sensor("binary_sensor.leak", "off", "moisture"), ["turn_off"]
        )

    async def test_an_old_alarm_can_still_be_answered(self) -> None:
        await self.smoke("on")
        box = self.home._outbox
        box.sent(await box.first(), "$alarm")
        for number in range(500):
            box.put("more", None)
            box.sent(await box.first(), f"${number}")
        self.assertEqual(self.guard.meant(box.number_of("$alarm")), [SMOKE])

    async def test_what_a_resident_ended_is_forgotten_for_good_once_it_is_calm(
        self,
    ) -> None:
        for calm in ("off", None):
            await self.smoke("on")
            await self.says("over", line=self.alarm())
            if calm is None:
                await self.after(lambda: self.hass.states.async_remove(SMOKE))
            else:
                await self.smoke(calm)
            again = guard.Guard(self.home)
            await again.start()
            self.addCleanup(again.stop)
            with self.subTest(calm):
                self.assertEqual(again._judged, {})

    async def test_a_detector_that_was_taken_away_is_forgotten(self) -> None:
        await self.smoke("on")
        await self.says("over", line=self.alarm())
        self.assertEqual(list(self.guard._judged), [SMOKE])
        await self.after(lambda: self.hass.states.async_remove(SMOKE))
        self.assertEqual(self.guard._judged, {})
        self.assertEqual(await self.smoke("on"), ["turn_on"])

    async def test_a_restart_does_not_forget_what_is_over(self) -> None:
        await self.smoke("on")
        await self.says("over", line=self.alarm())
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
        self.assertIn("broke off", self.written()[-1])

    async def test_no_siren_is_told(self) -> None:
        self.hass.states.async_remove(SIREN)
        entry = entity_registry.async_get(self.hass).async_get_or_create(
            "binary_sensor", "flat", "smoke", original_device_class="smoke"
        )
        self.assertIsNotNone(entry)
        self.clock.now += 11 * MINUTE
        await self.guard._check(None)
        self.assertTrue(any("no siren" in line for line in self.written()))

    async def silent(self, guarding: guard.Guard) -> bool:
        self.home._outbox.clear()
        await guarding._check(None)
        return any("silent" in line for line in self.written())

    async def test_only_the_time_that_was_watched_counts_as_silence(self) -> None:
        entity_registry.async_get(self.hass).async_get_or_create(
            "binary_sensor", "flat", "smoke", original_device_class="smoke"
        )
        await self.guard._check(None)
        await self.guard._save()
        self.clock.now += 3 * rules.DAY
        again = guard.Guard(self.home)
        await again.start()
        self.addCleanup(again.stop)
        self.assertFalse(await self.silent(again))
        self.clock.ahead += 3 * rules.DAY
        self.assertFalse(await self.silent(again))
        self.clock.now += rules.DAY
        self.assertTrue(await self.silent(again))

    async def checked(self, minutes: float) -> list[str]:
        self.guard._started = time.time()
        self.clock.now = self.guard._started + minutes * MINUTE
        self.home._outbox.clear()
        self.calls.clear()
        await self.guard._check(None)
        await self.hass.async_block_till_done()
        return self.written()

    async def test_one_dead_siren_of_two_is_told(self) -> None:
        entity_registry.async_get(self.hass).async_get_or_create(
            "binary_sensor", "flat", "smoke", original_device_class="smoke"
        )
        self.hass.states.async_set("siren.bedroom", "unavailable")
        self.assertEqual(await self.checked(9), [])
        told = await self.checked(11)
        self.assertEqual(len(told), 1)
        self.assertIn("siren.bedroom", told[0])
        self.assertIn("turn_on", self.calls)
        self.assertEqual(await self.checked(12), [])
        self.hass.states.async_set(SIREN, "unavailable")
        both = await self.checked(13)
        self.assertEqual(len(both), 1)
        self.assertIn("no siren", both[0])

    async def test_a_name_that_cannot_be_found_keeps_no_siren_silent(self) -> None:
        for part in ("label", "place"):
            with (
                self.subTest(part),
                mock.patch.object(self.home, part, side_effect=ValueError),
            ):
                self.home._outbox.clear()
                self.assertEqual(await self.smoke("on"), ["turn_on"])
                self.assertEqual(await self.later(1), ["turn_on"])
                self.assertIn("SMOKE: a sensor!", self.written()[0])
                await self.says("quiet", line=self.alarm())
                self.assertEqual(await self.later(1), [])
                await self.smoke("off")

    async def test_a_lost_memory_does_not_hide_an_alarm_at_the_start(self) -> None:
        await self.smoke("on")
        for broken in (
            mock.AsyncMock(side_effect=OSError),
            mock.AsyncMock(return_value={"heard": {}}),
        ):
            again = guard.Guard(self.home)
            self.calls.clear()
            with mock.patch.object(again._store, "async_load", broken):
                await again.start()
            self.addCleanup(again.stop)
            await self.hass.async_block_till_done()
            self.assertEqual(self.calls, ["turn_on"])

    async def test_a_siren_that_comes_back_rings_at_once(self) -> None:
        await self.after(lambda: self.hass.states.async_set(SIREN, "unavailable"))
        await self.smoke("on")

        def back() -> None:
            self.hass.states.async_set(SIREN, "off")

        self.assertEqual(await self.after(back), ["turn_on"])
        await self.says("quiet", line=self.alarm())
        await self.after(lambda: self.hass.states.async_set(SIREN, "unavailable"))
        self.assertEqual(await self.after(back), [])

    async def test_an_alarm_at_the_start_waits_for_the_chat(self) -> None:
        self.home.policy = self.home._last_good = self.home.chat = None
        await self.smoke("on")
        self.assertEqual(len(self.written()), 1)

    async def test_without_a_chat_nothing_piles_up(self) -> None:
        plain = policy.Policy({"lamps": False, "sockets": False}, None, ("", ""), {})
        self.home._last_good = plain
        await self.smoke("on")
        self.assertEqual(self.written(), [])
