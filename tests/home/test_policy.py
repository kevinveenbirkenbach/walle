import unittest

import yaml

from scripts.home.walle_home.policy import (
    ALONE,
    ASK,
    LAMP,
    NEVER,
    SENSOR,
    SOCKET,
    Entry,
    PolicyError,
    parse,
    rule_for,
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


class WhichRuleHolds(unittest.TestCase):
    def test_a_new_device_starts_as_ask(self) -> None:
        for kind in (LAMP, SOCKET, SENSOR):
            self.assertEqual(rule_for(kind, False, None), ASK)

    def test_a_socket_needs_to_be_known_before_it_switches_alone(self) -> None:
        self.assertEqual(rule_for(SOCKET, False, entry(plugged_in="")), ASK)
        self.assertEqual(rule_for(SOCKET, False, entry(hot=None)), ASK)
        self.assertEqual(rule_for(SOCKET, False, entry()), ALONE)

    def test_a_lamp_needs_no_word_about_what_is_plugged_in(self) -> None:
        self.assertEqual(rule_for(LAMP, False, entry(plugged_in="", hot=None)), ALONE)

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
                self.assertEqual(rule_for(LAMP, False, entry(name=name, **plain)), rule)
        self.assertEqual(rule_for(SOCKET, False, entry(name="oven light")), NEVER)
        self.assertEqual(rule_for(SENSOR, False, entry(name="heating room")), ALONE)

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
        ):
            with self.subTest(thing):
                found = rule_for(SOCKET, False, entry(plugged_in=thing))
                self.assertEqual(found, NEVER)
                self.assertEqual(rule_for(SOCKET, False, entry(name=thing)), NEVER)
        self.assertEqual(rule_for(SOCKET, False, entry(hot=True)), NEVER)

    def test_a_lock_stays_forbidden_even_when_the_file_allows_it(self) -> None:
        self.assertEqual(rule_for("other", True, entry()), NEVER)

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
