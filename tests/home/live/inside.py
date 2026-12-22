import logging
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, "/part")

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry, device_registry, entity_registry
from walle_home import ask, chat, guard, policy, things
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

    async def says(
        self, text: str, sender: str = RESIDENT, line: str | None = None
    ) -> None:
        await self.home._heard(sender, text, line)
        await self.hass.async_block_till_done()

    def written(self) -> list[str]:
        return self.home._outbox.texts()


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
        unit = Unit(name, name, "socket", False, f"switch.{name}", {}, None, None, ())
        return Thing(unit, "office", name, policy.ASK)

    def begin(self) -> tuple[str, str]:
        answer = self.home.asks.ask(self.fan, "on")
        self.assertEqual(answer["result"], "waiting")
        return answer["request"], self.home.asks._requests[answer["request"]].line

    def result(self, number: str) -> str:
        return self.home.asks.check(number)["result"]

    async def test_a_no_holds_for_ten_minutes(self) -> None:
        number, line = self.begin()
        await self.says("No.", line=line)
        self.assertEqual(self.result(number), "no")
        self.assertEqual(self.home.asks.ask(self.fan, "on")["result"], "refused")
        self.clock.now += 10 * MINUTE
        self.begin()
        self.assertEqual(self.switched, [])

    async def test_no_answer_and_a_late_yes_switch_nothing(self) -> None:
        number, line = self.begin()
        self.clock.now += 5 * MINUTE
        self.assertEqual(self.result(number), "expired")
        await self.says("yes", line=line)
        self.assertEqual(self.result(number), "expired")
        self.assertEqual(self.switched, [])
        self.assertEqual(self.home.asks.ask(self.fan, "on")["result"], "refused")

    async def test_only_a_reply_to_the_question_itself_switches(self) -> None:
        number, line = self.begin()
        for text, wrong in (("yes", None), ("yes", "another"), ("oh yes", line)):
            await self.says(text, line=wrong)
        await self.says("yes", "@walle:chat", line)
        self.assertEqual((self.result(number), self.switched), ("waiting", []))
        await self.says("Yes", line=line)
        self.assertEqual(self.switched, [("switch.fan", "on")])
        await self.says("yes", line=line)
        self.assertEqual(len(self.switched), 1)
        self.begin()

    async def test_walle_cannot_ask_all_night(self) -> None:
        asked = 0
        for minute in range(60):
            self.fan = self.socket(f"plug {minute}")
            asked += self.home.asks.ask(self.fan, "on")["result"] == "waiting"
            self.clock.now += MINUTE
        self.assertLessEqual(asked, ask.MOST_UNANSWERED + ask.MOST_OPEN)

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
        await self.says("quiet", "@walle:chat", self.alarm())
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
        await self.says("over", "@stranger:chat", self.alarm())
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
                await self.says(word, line=self.alarm())
                self.assertEqual(await self.later(1), [])
                await self.sensor(leak, "off", "moisture")
                await self.smoke("off")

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


def reply(event_id: str) -> dict:
    return {"m.in_reply_to": {"event_id": event_id}}


class Messages(Inside):
    async def test_what_was_not_sent_survives_a_restart_and_questions_do_not(
        self,
    ) -> None:
        box = self.home._outbox
        box.put("smoke", None)
        box.put("may I?", self.clock.now)
        await box._store.async_save(box._store._data["data_func"]())
        again = chat.Outbox(self.hass)
        await again.load()
        self.assertEqual(again.texts(), ["smoke"])
        again.drop(await again.first())
        self.assertEqual(again.texts(), [])

    async def test_a_late_message_says_when_it_was_written(self) -> None:
        now = chat.time.time()
        for age, late in ((10, False), (3600, True)):
            line = chat.Line("smoke", None, now - age, "1")
            self.assertEqual(chat._dated(line) != "smoke", late)

    async def test_one_bad_message_does_not_end_the_listening(self) -> None:
        heard: list[tuple[str, str | None]] = []

        async def hear(_sender: str, text: str, line: str | None) -> None:
            if text == "boom":
                raise ValueError(text)
            heard.append((text, line))

        box = self.home._outbox
        box.put("may I?", self.clock.now * 2)
        question = await box.first()
        box.sent(question, "$question")

        now = chat.time.time() * 1000
        content = {"msgtype": "m.text", "body": "yes"}
        good = {"type": "m.room.message", "origin_server_ts": now, "sender": RESIDENT}
        for event in (
            {},
            good | {"content": None},
            good | {"content": content | {"body": "boom"}},
            good | {"content": content | {"m.relates_to": {"rel_type": "m.replace"}}},
            good | {"content": content, "origin_server_ts": now - 3_600_000},
            good | {"content": content | {"m.relates_to": None}},
            good | {"content": content | {"m.relates_to": reply("$question")}},
            good | {"content": content | {"m.relates_to": reply("$walle")}},
        ):
            await chat._pass_on(event, hear, box)
        self.assertEqual(
            heard, [("yes", None), ("yes", question.number), ("yes", None)]
        )

    async def test_many_questions_push_no_alarm_out(self) -> None:
        box = self.home._outbox
        box.put("smoke", None)
        for minute in range(200):
            with mock.patch.object(chat.time, "time", lambda now=minute: now * 60.0):
                box.put("may I?", minute * 60.0 + 300)
        self.assertIn("smoke", box.texts())
        self.assertLess(len(box.texts()), 10)


class Files(Inside):
    async def test_a_file_that_cannot_be_read_lets_nothing_through(self) -> None:
        folder = self.home._folder
        folder.mkdir()
        for text in (b"\xff\xfe", b"version: 2026-13-45", b"[" * 5000):
            with self.subTest(text[:12]):
                (folder / "policy.yml").write_bytes(text)
                (folder / "secrets.yml").write_bytes(text)
                self.home.policy = self.home._last_good
                self.home.token_hash = "old"
                await self.home._reload()
                self.assertEqual((self.home.policy, self.home.token_hash), (None, None))


class Devices(Inside):
    def add(self, name: str, **values: object) -> str:
        registry = entity_registry.async_get(self.hass)
        return registry.async_get_or_create(
            "switch", "flat", name, device_id=self.device, **values
        ).entity_id

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        entry = SimpleNamespace(
            entry_id="1", subentries={}, domain="flat", disabled_by=None
        )
        config = SimpleNamespace(async_get_entry=lambda _id: entry)
        self.hass.config_entries = config
        self.device = (
            device_registry.async_get(self.hass)
            .async_get_or_create(config_entry_id="1", identifiers={("flat", "box")})
            .id
        )

    def rules(self, *keys: str) -> dict[str, str]:
        line = policy.Entry("iron", "hall", policy.NEVER, "iron", True, None)
        whole = policy.Policy({}, None, ("", ""), dict.fromkeys(keys, line))
        return {one.unit.key: one.rule for one in things.things(self.hass, whole)}

    async def test_never_stays_when_a_second_switch_appears(self) -> None:
        self.add("left")
        self.assertEqual(self.rules("flat:box"), {"flat:box": "never"})
        self.add("right")
        self.assertEqual(set(self.rules("flat:box").values()), {"never"})

    async def test_never_stays_when_one_half_is_switched_off_in_home_assistant(
        self,
    ) -> None:
        self.add("left")
        right = self.add("right")
        self.assertEqual(
            self.rules("flat:left"), {"flat:left": "never", "flat:right": "ask"}
        )
        entity_registry.async_get(self.hass).async_update_entity(
            right, disabled_by=entity_registry.RegistryEntryDisabler.USER
        )
        self.assertEqual(self.rules("flat:left"), {"flat:box": "never"})

    async def test_what_switches_others_is_no_device(self) -> None:
        registry = entity_registry.async_get(self.hass)
        self.add("left")
        for platform, name, owner in (
            ("group", "all", None),
            ("template", "all", self.device),
            ("switch_as_x", "all", self.device),
            ("zha", "switch_zha_group_0x0002", self.device),
            ("flat", "loose", None),
            ("flat", "members", self.device),
        ):
            entity = registry.async_get_or_create(
                "switch", platform, name, device_id=owner
            )
            if name == "members":
                members = {"entity_id": ["switch.oven"]}
                self.hass.states.async_set(entity.entity_id, "off", members)
        self.assertEqual(self.rules("flat:box"), {"flat:box": "never"})

    async def test_an_alarm_of_a_hidden_sensor_tells_the_room_alone(self) -> None:
        leak = entity_registry.async_get(self.hass).async_get_or_create(
            "binary_sensor",
            "flat",
            "leak",
            device_id=self.device,
            original_device_class="moisture",
        )
        line = policy.Entry("safe", "bedroom", policy.NEVER, "", None, None)
        people = self.home._last_good.chat
        self.home._last_good = policy.Policy({}, people, ("0", "0"), {"flat:box": line})
        for state in ("on", "off"):
            self.hass.states.async_set(leak.entity_id, state)
            self.home._guard._look(leak.entity_id)
        self.assertEqual(len(self.written()), 2)
        for text in self.written():
            self.assertIn("bedroom", text)
            self.assertNotIn("safe", text)

    async def test_the_name_of_a_hidden_device_stays_out_of_the_chat(self) -> None:
        self.add("left")
        battery = (
            entity_registry.async_get(self.hass)
            .async_get_or_create(
                "sensor",
                "flat",
                "battery",
                device_id=self.device,
                original_device_class="battery",
            )
            .entity_id
        )
        self.hass.states.async_set(battery, "5")
        for rule, named in ((policy.NEVER, False), (policy.ASK, True)):
            line = policy.Entry("safe", "bedroom", rule, "", None, None)
            people = self.home._last_good.chat
            plain = policy.Policy({}, people, ("0", "0"), {"flat:box": line})
            self.home._last_good = plain
            self.home._outbox.clear()
            self.home._guard._watch.told.clear()
            await self.home._guard._check(None)
            with self.subTest(rule):
                self.assertEqual(len(self.written()), 1)
                self.assertEqual("safe" in self.written()[0], named)

    async def test_a_device_that_fails_in_a_new_way_is_not_done(self) -> None:
        async def broken(_call: object) -> None:
            raise RuntimeError("new")

        self.hass.services.async_register("switch", "turn_on", broken)
        self.hass.states.async_set("switch.box", "off")
        with mock.patch.object(things, "SETTLE_SECONDS", 1):
            answer = await things.switch(self.hass, "switch.box", "on")
        self.assertEqual(answer["result"], "failed")


if __name__ == "__main__":
    unittest.main()
