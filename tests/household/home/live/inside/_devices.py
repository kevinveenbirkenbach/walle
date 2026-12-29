import time
from types import SimpleNamespace
from unittest import mock

from _common import MINUTE, SIREN, Inside
from homeassistant.helpers import device_registry, entity_registry
from walle_home import guard, policy, things, tools


class Devices(Inside):
    def add(self, name: str, **values: object) -> str:
        registry = entity_registry.async_get(self.hass)
        return registry.async_get_or_create(
            "switch", "flat", name, device_id=self.device, **values
        ).entity_id

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        entry = SimpleNamespace(
            entry_id="1", title="flat", subentries={}, domain="flat", disabled_by=None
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

    async def test_what_the_owner_says_decides_whether_it_has_to_cool_down(
        self,
    ) -> None:
        self.add("left")
        for name, plugged, slow in (
            ("Beamer", "box", True),
            ("wall", "projector", True),
            ("wall", "radio", False),
        ):
            line = policy.Entry(name, "hall", policy.ALONE, plugged, False, None)
            whole = policy.Policy({}, None, ("", ""), {"flat:box": line})
            with self.subTest(name=name, plugged=plugged):
                [thing] = things.things(self.hass, whole)
                self.assertEqual(
                    (thing.waits("on"), thing.waits("off")), (False, slow)
                )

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

    def part(self, domain: str, name: str, kind: str | None) -> str:
        registry = entity_registry.async_get(self.hass)
        return registry.async_get_or_create(
            domain, "flat", name, device_id=self.device, original_device_class=kind
        ).entity_id

    def beside(self) -> None:
        other = device_registry.async_get(self.hass).async_get_or_create(
            config_entry_id="1", identifiers={("flat", "beside")}, name="beside"
        )
        entity_registry.async_get(self.hass).async_get_or_create(
            "switch", "flat", "beside", device_id=other.id
        )

    async def test_one_broken_device_stops_neither_alarm_nor_warning(self) -> None:
        self.beside()
        smoke = self.part("binary_sensor", "smoke", "smoke")
        self.hass.states.async_set(self.part("sensor", "cell", "battery"), "5")
        self.hass.states.async_set(SIREN, "off")
        rung: list[str] = []

        async def ring(call: object) -> None:
            rung.append(call.service)

        self.hass.services.async_register("siren", "turn_on", ring)
        real = things._units_of

        def broken(names: tuple[str, str], *rest: object) -> list[things.Unit]:
            if names[1] == "beside":
                raise TypeError("a new kind of device")
            return real(names, *rest)

        with mock.patch.object(things, "_units_of", broken):
            seen = [thing.unit.key for thing in self.home.visible()]
            self.assertEqual(seen, ["flat:box"])
            await self.home._guard._check(None)
            self.assertTrue(any("battery" in line for line in self.written()))
            await self.hass.async_block_till_done()
            rung.clear()
            self.hass.states.async_set(smoke, "on")
            self.home._guard._look(smoke)
            await self.hass.async_block_till_done()
        self.assertEqual(rung, ["turn_on"])
        self.assertTrue(self.home._guard.rings)
        self.assertIn("SMOKE", self.written()[-1])

    async def test_an_alarm_of_a_broken_device_tells_no_name(self) -> None:
        smoke = self.part("binary_sensor", "smoke", "smoke")
        self.hass.states.async_set(smoke, "on")
        with mock.patch.object(things, "_units_of", side_effect=TypeError):
            self.home._guard._look(smoke)
        self.assertTrue(self.home._guard.rings)
        self.assertIn("SMOKE: a sensor!", self.written()[-1])

    async def test_a_number_in_the_place_of_an_id_breaks_nothing(self) -> None:
        entry = entity_registry.async_get(self.hass).async_get(self.add("left"))
        fields = "entity_id domain platform device_id disabled_by entity_category"
        fields += " device_class original_device_class name original_name"
        plain = {field: getattr(entry, field) for field in fields.split()}
        both = [SimpleNamespace(**plain, unique_id=one) for one in ("left", 5)]
        known = SimpleNamespace(entities=dict(enumerate(both)))
        with mock.patch.object(things.entity_registry, "async_get", return_value=known):
            keys = {unit.key for unit in things.units(self.hass)}
        self.assertEqual(keys, {"flat:left", "flat:5"})

    async def test_without_good_rules_the_chat_hears_no_name(self) -> None:
        leak = self.part("binary_sensor", "leak", "moisture")
        self.hass.states.async_set(self.part("sensor", "cell", "battery"), "5")
        device_registry.async_get(self.hass).async_update_device(
            self.device, name_by_user="safe"
        )
        self.home.policy = self.home._last_good = None
        await self.home._guard._check(None)
        self.hass.states.async_set(leak, "on")
        self.home._guard._look(leak)
        self.assertIn("WATER: a sensor!", self.written()[-1])
        self.assertFalse([line for line in self.written() if "safe" in line])

    async def test_a_dead_siren_is_told_without_its_name(self) -> None:
        siren = self.part("siren", "siren", None)
        device_registry.async_get(self.hass).async_update_device(
            self.device, name_by_user="over the safe"
        )
        self.hass.states.async_set(siren, "unavailable")
        self.home._guard._started = time.time()
        self.clock.now = time.time() + 11 * MINUTE
        await self.home._guard._check(None)
        self.assertEqual(self.written(), [guard.HIDDEN])

    async def test_a_door_opener_on_a_relay_is_never(self) -> None:
        self.add("left")
        registry = device_registry.async_get(self.hass)
        plain = policy.Entry("radio", "hall", policy.ALONE, "radio", False, None)
        door = policy.Entry("Türöffner", "hall", policy.ALONE, "relay", False, None)
        for makers, line, rule in (
            ("plug", plain, policy.ALONE),
            ("plug", door, policy.NEVER),
            ("Garage Door Opener", plain, policy.NEVER),
        ):
            registry.async_update_device(self.device, name=makers, name_by_user="bertha")
            whole = policy.Policy({}, None, ("", ""), {"flat:box": line})
            with self.subTest(makers=makers, name=line.name):
                found = [one.rule for one in things.things(self.hass, whole)]
                self.assertEqual(found, [rule])

    async def test_the_name_of_the_only_switch_counts_as_well(self) -> None:
        relay = self.add("left")
        line = policy.Entry("radio", "hall", policy.ALONE, "radio", False, None)
        whole = policy.Policy({}, None, ("", ""), {"flat:box": line})
        for name, given, rule in (
            (None, "Switch", policy.ALONE),
            ("Garage door", "Switch", policy.NEVER),
            ("Left", "Garage door", policy.NEVER),
        ):
            entity_registry.async_get(self.hass).async_update_entity(
                relay, name=name, original_name=given
            )
            with self.subTest(name=name, given=given):
                found = [one.rule for one in things.things(self.hass, whole)]
                self.assertEqual(found, [rule])

    async def test_a_relay_that_moves_a_door_or_a_valve_is_never(self) -> None:
        self.add("left")
        line = policy.Entry("radio", "hall", policy.ALONE, "radio", False, None)
        for domain in ("cover", "valve"):
            part = self.part(domain, domain, None)
            for one in things.things(
                self.hass, policy.Policy({}, None, ("", ""), {"flat:box": line})
            ):
                with self.subTest(domain):
                    self.assertEqual(one.rule, policy.NEVER)
            entity_registry.async_get(self.hass).async_remove(part)

    def knows(self, line: policy.Entry) -> None:
        """
        Args:
            line: what the owner wrote about the device.
        """
        people = self.home._last_good.chat
        self.home.policy = self.home._last_good = policy.Policy(
            {"lamps": True, "sockets": True}, people, ("0", "0"), {"flat:box": line}
        )

    async def test_a_relay_beside_a_door_stays_watched(self) -> None:
        relay = self.add("left")
        self.part("cover", "cover", None)
        self.knows(
            policy.Entry("pump", "hall", policy.ASK, "pump", False, policy.MUST_BE_ON)
        )
        self.assertEqual([one.switch for one in things.units(self.hass)], [relay])
        self.assertEqual(self.home.visible(), [])
        for state, count in (("on", 0), ("off", 1)):
            self.hass.states.async_set(relay, state)
            facts = self.home._guard._sockets.kept_on(
                self.home.kept_on(),
                things.units(self.hass),
                self.home.hidden(),
                time.time(),
            )
            with self.subTest(state):
                self.assertEqual(len(facts), count)

    async def test_a_door_without_a_relay_stays_hidden_with_its_battery(self) -> None:
        self.part("binary_sensor", "open", "garage_door")
        cell = self.part("sensor", "cell", "battery")
        for domain in ("cover", "valve"):
            part = self.part(domain, domain, None)
            with self.subTest(domain):
                self.assertEqual(self.rules(), {"flat:box": "never"})
                [door] = things.units(self.hass)
                self.assertEqual((door.readings, door.battery), ({}, cell))
            entity_registry.async_get(self.hass).async_remove(part)

    async def test_a_valve_whose_sensor_is_silent_is_told_without_its_name(
        self,
    ) -> None:
        self.part("valve", "valve", None)
        flow = self.part("sensor", "flow", "volume_flow_rate")
        self.knows(policy.Entry("safe", "cellar", policy.NEVER, "", None, None))
        self.home._guard._started = self.clock.now
        await self.shows(flow, "0")
        self.assertEqual(await self.later(23 * 60), [])
        await self.shows(flow, "0")
        self.assertEqual(await self.later(23 * 60), [])
        self.assertEqual(await self.later(2 * 60), [guard.HIDDEN])
        listed = await tools.ListDevices(self.home).answer(self.home.policy, {})
        self.assertEqual(listed, {"devices": []})
        order = {"room": "cellar", "device": "safe", "action": "off"}
        answer = await tools.SwitchDevice(self.home).answer(self.home.policy, order)
        self.assertEqual(answer, {"result": "unknown device"})

    async def test_the_name_of_a_lamp_lifts_no_ban_of_its_maker(self) -> None:
        registry = entity_registry.async_get(self.hass)
        lamp = registry.async_get_or_create(
            "light", "flat", "lamp", device_id=self.device
        ).entity_id
        for makers, name, given in (
            ("Oven", None, "Light"),
            ("Garage Door Opener", "Light", None),
        ):
            device_registry.async_get(self.hass).async_update_device(
                self.device, name=makers, name_by_user="bertha"
            )
            registry.async_update_entity(lamp, name=name, original_name=given)
            with self.subTest(makers):
                self.assertEqual(self.rules(), {"flat:box": "never"})

    async def test_a_device_that_fails_in_a_new_way_is_not_done(self) -> None:
        async def broken(_call: object) -> None:
            raise RuntimeError("new")

        self.hass.services.async_register("switch", "turn_on", broken)
        self.hass.states.async_set("switch.box", "off")
        with mock.patch.object(things, "SETTLE_SECONDS", 1):
            answer = await things.switch(self.hass, "switch.box", "on")
        self.assertEqual(answer["result"], "failed")
