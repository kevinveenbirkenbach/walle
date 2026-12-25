import unicodedata
import unittest

import yaml

from scripts.household.home.walle_home.policy import (
    ALONE,
    ASK,
    LAMP,
    MUST_BE_ON,
    NEVER,
    SENSOR,
    SOCKET,
    Entry,
    PolicyError,
    cools,
    parse,
    rule_for,
    spoils,
    switched_on,
)

GOOD = {
    "version": 1,
    "stages": {"lamps": True, "sockets": False},
    "chat": {
        "homeserver": "https://chat.example.org",
        "room": "!room:example.org",
        "agent": "@agent:example.org",
        "residents": ["@one:example.org"],
    },
    "quiet": {"from": "22:00", "to": "07:00"},
    "devices": {"zha:1": {"name": "lamp", "room": "kitchen", "rule": "alone"}},
}


def entry(**changes: object) -> Entry:
    normal = {
        "name": "plug",
        "room": "office",
        "rule": ALONE,
        "plugged_in": "fan",
        "hot": False,
        "guard": None,
    }
    return Entry(**(normal | changes))


def holds(kind: str, line: Entry | None) -> str:
    return rule_for(kind, False, "plug", "plug", line)


class WhichRuleHolds(unittest.TestCase):
    def test_a_new_device_starts_as_ask(self) -> None:
        for kind in (LAMP, SOCKET, SENSOR):
            self.assertEqual(holds(kind, None), ASK)

    def test_a_socket_needs_to_be_known_before_it_switches_alone(self) -> None:
        self.assertEqual(holds(SOCKET, entry(plugged_in="")), ASK)
        self.assertEqual(holds(SOCKET, entry(hot=None)), ASK)
        self.assertEqual(holds(SOCKET, entry()), ALONE)

    def test_a_lamp_needs_no_word_about_what_is_plugged_in(self) -> None:
        self.assertEqual(holds(LAMP, entry(plugged_in="", hot=None)), ALONE)

    def test_the_light_of_a_stove_is_no_stove(self) -> None:
        plain = {"plugged_in": "", "hot": None}
        for name, rule in (
            ("stove light", ALONE),
            ("Backofenlampe", ALONE),
            ("Kochinsel", ALONE),
            ("theatre lamp", ALONE),
            ("heat lamp", NEVER),
            ("heater lamp", NEVER),
            ("Heizlampe", NEVER),
            ("Infrarotlampe", NEVER),
            ("oven", NEVER),
        ):
            with self.subTest(name):
                self.assertEqual(holds(LAMP, entry(name=name, **plain)), rule)
        self.assertEqual(holds(SOCKET, entry(name="oven light")), NEVER)
        self.assertEqual(holds(SENSOR, entry(name="heating room")), ALONE)

    def test_hot_things_are_never_switched_whatever_the_rule_says(self) -> None:
        for thing in (
            "iron",
            "Backofen",
            "Wasserkocher",
            "space heater",
            "Bügeleisen",
            "hot plate",
            "Elektroheizung",
            "hair straightener",
            "Airfryer",
            "Heißluftfritteuse",
            "Herdplatte",
            "hotplate",
            "heaters",
            "Infrarotheizung",
            "Tauchsieder",
            "Ovens",
            "Elektroherd",
            "oven_1",
            "SmartOven2",
            "KaffeeMaschine",
        ):
            with self.subTest(thing):
                found = holds(SOCKET, entry(plugged_in=thing))
                self.assertEqual(found, NEVER)
                self.assertEqual(holds(SOCKET, entry(name=thing)), NEVER)
        self.assertEqual(holds(SOCKET, entry(hot=True)), NEVER)

    def test_a_lock_stays_forbidden_even_when_the_file_allows_it(self) -> None:
        self.assertEqual(rule_for("other", True, "plug", "plug", entry()), NEVER)

    def test_a_relay_at_a_door_counts_like_a_lock(self) -> None:
        for thing in (
            "Türöffner",
            unicodedata.normalize("NFD", "Türöffner"),
            "Haustuer",
            "Garagentor",
            "Garagentorantrieb",
            "Hoftor",
            "Tor 1",
            "Schloß",
            "Schranke",
            "Alarmanlage",
            "door opener",
            "garage door",
            "GarageDoorControl",
            "front_door_2",
            "gate",
            "SmartLock",
            "burglar alarm",
        ):
            with self.subTest(thing):
                plain = entry()
                for found in (
                    holds(SOCKET, entry(plugged_in=thing)),
                    holds(SOCKET, entry(name=thing)),
                    holds(SOCKET, entry(room=thing)),
                    rule_for(SOCKET, False, "plug", thing, plain),
                    rule_for(SOCKET, False, thing, "plug", None),
                ):
                    self.assertEqual(found, NEVER)

    def test_what_only_looks_like_a_door_keeps_its_rule(self) -> None:
        for thing in (
            "Ventilator",
            "Ventilatorsteuerung",
            "Monitor",
            "Motor",
            "projector",
            "Outdoor plug",
            "SmartOutdoorPlug",
            "clock radio",
            "power block",
            "Türkis",
            "Schrank",
            "gateway",
            "store room",
        ):
            with self.subTest(thing):
                self.assertEqual(holds(SOCKET, entry(name=thing)), ALONE)

    def test_a_projector_has_to_cool_down(self) -> None:
        for thing in ("projector", "Beamer", "Deckenprojektor", "HomeProjector"):
            self.assertTrue(cools(thing), thing)
        for thing in ("printer", "Laserdrucker", "3D-Drucker", "LaserPrinter"):
            self.assertTrue(cools(thing), thing)
        self.assertFalse(cools("lamp project"))

    def test_what_keeps_food_cold_is_known(self) -> None:
        for thing in ("freezer", "Tiefkühlschrank", "Gefriertruhe", "deep freeze"):
            self.assertTrue(spoils(thing), thing)
        self.assertFalse(spoils("fan"))

    def test_the_light_and_the_sensor_of_a_door_are_no_door(self) -> None:
        for name in ("front door light", "Haustürlampe", "Torbeleuchtung"):
            with self.subTest(name):
                self.assertEqual(holds(LAMP, entry(name=name)), ALONE)
        self.assertEqual(holds(LAMP, entry(name="lamp", room="Haustür")), ALONE)
        self.assertEqual(holds(LAMP, entry(name="Türöffner")), NEVER)
        self.assertEqual(holds(SENSOR, entry(name="fridge door")), ALONE)

    def test_a_hot_room_says_nothing_about_its_sockets(self) -> None:
        self.assertEqual(holds(SOCKET, entry(room="sauna")), ALONE)

    def test_the_name_in_home_assistant_counts_until_the_owner_gave_one(self) -> None:
        self.assertEqual(rule_for(SOCKET, False, "toaster", "plug", None), NEVER)
        self.assertEqual(rule_for(SOCKET, False, "toaster", "plug", entry()), ALONE)
        self.assertEqual(rule_for(SOCKET, False, "plug", "Heater Plug", entry()), NEVER)

    def test_a_device_that_somebody_names_after_a_door_is_a_lock_whatever_its_line_says(self) -> None:
        for name in ("Front Door", "Garagentor", "Haustürschloss", "Alarm"):
            with self.subTest(name):
                self.assertEqual(rule_for(SOCKET, False, name, "plug", entry()), NEVER)
        self.assertEqual(rule_for(LAMP, False, "door light", "bulb", entry()), ALONE)

    def test_each_kind_waits_for_its_own_stage(self) -> None:
        policy = parse(yaml.safe_dump(GOOD))
        self.assertTrue(switched_on(policy, LAMP))
        self.assertFalse(switched_on(policy, SOCKET))
        self.assertFalse(switched_on(policy, SENSOR))


class WhichFileIsGood(unittest.TestCase):
    def refused(self, text: str, names: str) -> None:
        with self.assertRaisesRegex(PolicyError, names):
            parse(text)

    def changed(self, **changes: object) -> str:
        return yaml.safe_dump(GOOD | changes)

    def test_a_good_file_is_read(self) -> None:
        policy = parse(yaml.safe_dump(GOOD))
        self.assertEqual(policy.devices["zha:1"].room, "kitchen")
        self.assertEqual(policy.chat.residents, {"@one:example.org"})

    def test_every_missing_key_is_named(self) -> None:
        for key in GOOD:
            with self.subTest(key):
                rest = {name: value for name, value in GOOD.items() if name != key}
                self.refused(yaml.safe_dump(rest), key)

    def test_a_misspelt_key_is_named(self) -> None:
        device = {"name": "a", "room": "b", "rule": "ask", "hto": True}
        self.refused(self.changed(devices={"zha:1": device}), "hto")

    def test_a_device_listed_twice_is_refused(self) -> None:
        line = '  "zha:1": {name: a, room: b, rule: never}\n'
        text = self.changed(devices=None).replace("devices: null", "devices:")
        self.refused(text.replace("devices:\n", f"devices:\n{line}{line}"), "zha:1")

    def test_two_devices_with_one_name_are_refused(self) -> None:
        lamp = {"name": "Lamp", "room": "kitchen", "rule": "ask"}
        again = {"name": "lamp", "room": "Kitchen", "rule": "ask"}
        self.refused(self.changed(devices={"a": lamp, "b": again}), "two devices")

    def test_walle_cannot_be_a_resident(self) -> None:
        chat = GOOD["chat"] | {"residents": ["@agent:example.org"]}
        self.refused(self.changed(chat=chat), "agent")

    def test_the_chat_must_be_encrypted_on_its_way(self) -> None:
        chat = GOOD["chat"] | {"homeserver": "http://chat.example.org"}
        self.refused(self.changed(chat=chat), "homeserver")

    def test_an_unknown_rule_is_refused(self) -> None:
        device = {"name": "a", "room": "b", "rule": "always"}
        self.refused(self.changed(devices={"zha:1": device}), "rule")

    def test_a_device_can_have_to_be_on(self) -> None:
        device = {"name": "a", "room": "b", "rule": "never", "guard": "must be on"}
        policy = parse(self.changed(devices={"zha:1": device}))
        self.assertEqual(policy.devices["zha:1"].guard, MUST_BE_ON)
        device["guard"] = "must be of"
        self.refused(self.changed(devices={"zha:1": device}), "guard")

    def test_the_power_of_a_device_at_rest_is_a_number_of_watts(self) -> None:
        device = {"name": "a", "room": "b", "rule": "ask"}
        for watts in (0, 5, 0.4):
            line = device | {"standby": watts}
            policy = parse(self.changed(devices={"zha:1": line}))
            self.assertEqual(policy.devices["zha:1"].standby, watts)
        self.assertIsNone(
            parse(self.changed(devices={"zha:1": device})).devices["zha:1"].standby
        )
        for wrong in ("5 W", True, -1, float("nan"), float("inf"), [5]):
            with self.subTest(wrong):
                line = device | {"standby": wrong}
                self.refused(self.changed(devices={"zha:1": line}), "standby")

    def test_an_unquoted_time_is_refused(self) -> None:
        text = self.changed().replace("'22:00'", "22:00")
        self.refused(text, "quiet.from")

    def test_sockets_come_after_lamps(self) -> None:
        stages = {"lamps": False, "sockets": True}
        self.refused(self.changed(stages=stages), "lamps")

    def test_no_yaml_and_no_mapping_are_refused(self) -> None:
        for text in ("", "- a\n", "a: [", "version: 1\n"):
            with self.subTest(text), self.assertRaises(PolicyError):
                parse(text)
