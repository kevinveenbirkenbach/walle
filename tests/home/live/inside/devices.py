from types import SimpleNamespace
from unittest import mock

from common import Inside
from homeassistant.helpers import device_registry, entity_registry
from walle_home import policy, things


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

    async def test_a_lamp_of_the_maker_that_the_owner_calls_hot_is_never(self) -> None:
        registry = entity_registry.async_get(self.hass)
        for half in ("left", "right"):
            registry.async_get_or_create("light", "flat", half, device_id=self.device)
        device_registry.async_get(self.hass).async_update_device(
            self.device, name_by_user="boiler", name="LED dimmer"
        )
        self.assertEqual(set(self.rules().values()), {"never"})

    async def test_the_name_of_one_half_says_nothing_about_the_other(self) -> None:
        self.add("left", original_name="left")
        self.add("right", original_name="right")
        registry = device_registry.async_get(self.hass)
        line = policy.Entry("radio", "kitchen", policy.ALONE, "radio", False, None)
        for ours, makers, rule in (
            ("toaster", "double plug", policy.ALONE),
            (None, "double plug", policy.ALONE),
            (None, "heater", policy.NEVER),
        ):
            registry.async_update_device(self.device, name_by_user=ours, name=makers)
            whole = policy.Policy({}, None, ("", ""), {"flat:left": line})
            found = {t.name: t.rule for t in things.things(self.hass, whole)}
            with self.subTest(ours=ours, makers=makers):
                self.assertEqual(found["radio"], rule)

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
        second = entity_registry.async_get(self.hass).async_get_or_create(
            "binary_sensor",
            "flat",
            "second leak",
            device_id=self.device,
            original_name="safe, left side",
            original_device_class="moisture",
        )
        for sensor in (leak.entity_id, second.entity_id):
            for state in ("on", "off"):
                self.hass.states.async_set(sensor, state)
                self.home._guard._look(sensor)
        self.hass.states.async_set(leak.entity_id, "on")
        self.home._guard._look(leak.entity_id)
        self.hass.states.async_remove(leak.entity_id)
        entity_registry.async_get(self.hass).async_remove(leak.entity_id)
        self.home._guard._look(leak.entity_id)
        self.assertEqual(len(self.written()), 6)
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
