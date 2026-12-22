import re
import secrets
import time

import yaml

from scripts.home.wizard import entries

from .stand import (
    HERE,
    HOUSE,
    RESIDENT,
    ROOM,
    ROOT,
    STRANGER,
    Stand,
    docker,
    fingerprint,
    until,
)

COMPONENT = ROOT / "scripts" / "home" / "walle_home"
DEVICES = {
    "flat:lamp": {"name": "lamp", "room": "kitchen", "rule": "alone"},
    "flat:plug": {
        "name": "fan",
        "room": "office",
        "rule": "ask",
        "plugged_in": "fan",
        "hot": False,
    },
    "flat:oven": {"name": "stand", "room": "kitchen", "rule": "never"},
    "flat:smoke": {"name": "smoke detector", "room": "hall", "rule": "alone"},
    "flat:water": {"name": "leak sensor", "room": "bath", "rule": "alone"},
    "flat:fridge": {
        "name": "fridge door",
        "room": "kitchen",
        "rule": "alone",
        "guard": "fridge",
    },
}


def policy(**changes: object) -> str:
    chat = {
        "homeserver": "https://chat:8448",
        "room": ROOM,
        "agent": "@walle:chat",
        "residents": [RESIDENT],
    }
    whole = {
        "version": 1,
        "stages": {"lamps": True, "sockets": True},
        "chat": chat,
        "quiet": {"from": "22:00", "to": "07:00"},
        "devices": DEVICES,
    }
    return yaml.safe_dump(whole | changes)


class Flat(Stand):
    configuration = "default_config:\nflat:\n"
    components = (COMPONENT, HERE / "flat")

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.chat_box = cls.start_chat()
        cls.home = cls.start_home()
        cls.hub = cls.sign_in(cls.home)
        token = secrets.token_urlsafe(32)
        known = {"walle": fingerprint(token), "matrix": HOUSE}
        cls.hub.save("secrets.yml", yaml.safe_dump(known))
        cls.hub.save("policy.yml", policy())
        entries.ensure(cls.hub)
        cls.walle_box = cls.start_walle(token)

    def state(self, entity_id: str) -> dict:
        return self.hub.rest("GET", f"/api/states/{entity_id}", None)

    def is_now(self, entity_id: str, state: str, seconds: float) -> None:
        def reached() -> bool:
            return self.state(entity_id)["state"] == state

        until(f"{entity_id} {state}", seconds, reached)

    def flat(self, service: str, **values: object) -> None:
        self.hub.ask(
            "call_service", domain="flat", service=service, service_data=values
        )

    def rules(self, **changes: object) -> None:
        self.hub.save("policy.yml", policy(**changes))
        time.sleep(6)

    def code(self, before: int) -> str:
        def asked() -> str | None:
            found = re.search(r"yes (\d{4})", "\n".join(self.heard()[before:]))
            return found and found[1]

        return until("the question in the chat", 10, asked)


class WhatWalleMayDo(Flat):
    def test_a_lamp_on_alone_switches(self) -> None:
        answer = self.walle("switch", "kitchen", "lamp", "on")
        self.assertEqual(answer, {"result": "done", "state": "on"})
        self.assertEqual(self.state("light.ceiling_lamp")["state"], "on")
        self.walle("switch", "kitchen", "lamp", "off")
        self.assertEqual(self.state("light.ceiling_lamp")["state"], "off")

    def test_a_lamp_that_does_not_follow_is_not_done(self) -> None:
        self.flat("cut", key="lamp-light", broken=True)
        self.addCleanup(self.flat, "cut", key="lamp-light", broken=False)
        answer = self.walle("switch", "kitchen", "lamp", "on")
        self.assertEqual((answer["result"], answer["state"]), ("failed", "off"))

    def test_a_socket_on_ask_waits_for_the_yes_of_a_resident(self) -> None:
        before = len(self.heard())
        answer = self.walle("switch", "office", "fan", "on")
        self.assertEqual(answer["result"], "waiting")
        code = self.code(before)
        self.write(STRANGER, f"yes {code}")
        self.write("@walle:chat", f"yes {code}")
        time.sleep(1)
        self.assertEqual(self.state("switch.smart_plug")["state"], "off")
        waiting = self.walle("check", answer["request"], "--wait", "0")
        self.assertEqual(waiting["result"], "waiting")
        self.write(RESIDENT, f"yes {code}")
        done = self.walle("check", answer["request"], "--wait", "20")
        self.assertEqual(done, {"result": "done", "state": "on"})
        self.assertEqual(self.state("switch.smart_plug")["state"], "on")

    def test_an_oven_on_never_is_not_visible(self) -> None:
        names = {row["device"] for row in self.walle("list")["devices"]}
        self.assertIn("lamp", names)
        self.assertNotIn("stand", names)
        self.assertFalse({"Oven", "Front door", "Siren"} & names)
        oven = self.walle("switch", "kitchen", "stand", "on")
        nothing = self.walle("switch", "kitchen", "no such thing", "on")
        self.assertEqual(oven, nothing)
        self.assertEqual(self.state("switch.oven")["state"], "off")

    def test_a_new_socket_is_shown_as_ask(self) -> None:
        rows = self.walle("list")["devices"]
        new = [row for row in rows if row["room"] == "new"]
        self.assertEqual([row["may"] for row in new], ["ask"])

    def test_nothing_is_switched_before_the_owner_switched_on_the_stage(self) -> None:
        self.rules(stages={"lamps": False, "sockets": False})
        self.addCleanup(self.rules)
        answer = self.walle("switch", "kitchen", "lamp", "on")
        self.assertEqual(answer["result"], "refused")
        self.assertEqual(self.state("light.ceiling_lamp")["state"], "off")

    def test_a_broken_policy_lets_nothing_through(self) -> None:
        self.hub.save("policy.yml", "version: 1\n")
        self.addCleanup(self.rules)
        time.sleep(6)
        answer = self.walle("switch", "kitchen", "lamp", "on")
        self.assertEqual(answer["result"], "refused")
        self.assertEqual(self.walle("list")["result"], "refused")

    def test_a_wrong_token_gets_nothing(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "401"):
            docker(
                "exec",
                "-e",
                "HOME_TOKEN_FILE=/etc/hostname",
                self.walle_box,
                "python3",
                "/skill/scripts/home.py",
                "list",
            )


class WhenEverythingElseIsDown(Flat):
    def test_smoke_rings_without_walle_and_network_and_the_message_follows(
        self,
    ) -> None:
        docker("stop", "-t", "0", self.walle_box)
        docker("network", "disconnect", self.mark, self.home)
        for key, wet in (("smoke-contact", "smoke"), ("water-contact", "water")):
            with self.subTest(wet):
                begin = time.monotonic()
                self.flat("show", key=key, state="on")
                self.is_now("siren.siren", "on", 5)
                print(f"\n{wet}: siren on after {time.monotonic() - begin:.2f} s")
                self.flat("show", key=key, state="off")
                self.is_now("siren.siren", "off", 5)
        with self.subTest("the messages wait for the network"):
            self.assertEqual(self.warned("smoke detector"), [])
            docker("network", "connect", self.mark, self.home)
            until("the message", 90, lambda: self.warned("smoke detector"))
            until("the message", 30, lambda: self.warned("leak sensor"))
            print("\n" + "\n".join(self.heard()))

    def warned(self, name: str) -> list[str]:
        return [line for line in self.heard() if name in line]


class WhenSomethingNeedsCare(Flat):
    def test_the_chat_works_and_a_resident_can_end_a_false_alarm_in_it(self) -> None:
        before = len(self.heard())
        self.hub.ask("walle_home/hello")
        self.assertEqual(len(self.heard()), before + 1)
        self.flat("show", key="water-contact", state="on")
        self.is_now("siren.siren", "on", 5)
        self.write("@walle:chat", "over")
        time.sleep(1)
        self.assertEqual(self.state("siren.siren")["state"], "on")
        self.write(RESIDENT, "over")
        self.is_now("siren.siren", "off", 5)
        self.flat("show", key="water-contact", state="off")

    def test_an_open_fridge_and_a_low_battery_chirp_and_then_write(self) -> None:
        self.rules(quiet={"from": "00:00", "to": "00:00"})
        events = self.hub.follow("subscribe_events", event_type="state_changed")
        self.flat("show", key="smoke-battery", state="5")
        self.flat("show", key="fridge-contact", state="on")
        for name, seconds in (("smoke detector", 90), ("fridge door", 270)):
            with self.subTest(name):
                self.assertEqual(self.siren(events, seconds), ["on", "off"])
                found = [line for line in self.heard() if name in line]
                print(f"\n{found}")
                self.assertEqual(len(found), 1)

    def siren(self, events: int, seconds: float) -> list[str]:
        end, seen = time.monotonic() + seconds, []
        while len(seen) < 2 and time.monotonic() < end:
            event = self.hub.event(events, end - time.monotonic())
            if event and event["data"]["entity_id"] == "siren.siren":
                seen.append(event["data"]["new_state"]["state"])
        return seen
