import secrets
import time

import yaml

from scripts.household.home.wizard.hub import ensure_tools

from ._stand import (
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

FLOOD = """
import http.client, json, resource, socket
resource.setrlimit(resource.RLIMIT_NOFILE, (5000, 5000))
token = open("/token").read()
answers = {}
many = {"name": {}, "arguments": {}} | {f"key{number}": number for number in range(3000)}
odd = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "prompts/get", "params": many})
for kind, text in ((b"\\xff", "["), (token.encode(), "[" * 20000), (token.encode(), odd)):
    for _ in range(22):
        call = http.client.HTTPConnection("home", 8092, timeout=20)
        head = {"Authorization": b"Bearer " + kind, "Accept": "application/json"}
        call.request("POST", "/mcp", text, head | {"Content-Type": "application/json"})
        status = call.getresponse().status
        answers[status] = answers.get(status, 0) + 1
        call.close()
lines = []
for _ in range(3000):
    line = socket.socket()
    line.settimeout(5)
    try:
        line.connect(("home", 8092))
        lines.append(line)
    except OSError:
        line.close()
print(answers, len(lines), "connections")
"""
COMPONENT = ROOT / "scripts" / "household" / "home" / "walle_home"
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
    components = (COMPONENT, HERE / "fixtures" / "flat")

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
        ensure_tools(cls.hub)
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

    def question(self, before: dict[str, str]) -> str:
        def asked() -> str | None:
            return next(iter(self.notes().keys() - before.keys()), None)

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
        before = self.notes()
        answer = self.walle("switch", "office", "fan", "on")
        self.assertEqual(answer["result"], "waiting")
        question = self.question(before)
        self.write(STRANGER, "yes", question)
        self.write("@walle:chat", "yes", question)
        self.write(RESIDENT, "yes", None)
        self.write(RESIDENT, "yes", self.forged(self.notes()[question]))
        time.sleep(1)
        self.assertEqual(self.state("switch.smart_plug")["state"], "off")
        waiting = self.walle("check", answer["request"], "--wait", "0")
        self.assertEqual(waiting["result"], "waiting")
        self.write(RESIDENT, "Yes", question)
        done = self.walle("check", answer["request"], "--wait", "20")
        self.assertEqual(done, {"result": "done", "state": "on"})
        self.assertEqual(self.state("switch.smart_plug")["state"], "on")

    def forged(self, text: str) -> str:
        self.write("@walle:chat", text.replace("fan", "lamp"), None)
        return self.chat("GET", "/log", HOUSE, None)[-1]["event_id"]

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


class WhenWalleAsksTooMuch(Flat):
    def test_a_flood_of_connections_and_broken_requests_changes_nothing(self) -> None:
        since = docker("inspect", "-f", "{{.State.StartedAt}}", self.home)
        log = self.config / "home-assistant.log"
        size = log.stat().st_size
        seen = docker("exec", self.walle_box, "python3", "-c", FLOOD)
        print(f"\n{seen}")
        self.flat("show", key="smoke-contact", state="on")
        self.addCleanup(self.flat, "show", key="smoke-contact", state="off")
        self.is_now("siren.siren", "on", 1)
        now = docker("inspect", "-f", "{{.State.StartedAt}}", self.home)
        self.assertEqual(since, now)
        self.assertLess(log.stat().st_size - size, 100_000)

        def back() -> bool:
            return self.walle("list")["devices"] != []

        until("walle's way in", 60, back)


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
        before = self.notes()
        self.flat("show", key="water-contact", state="on")
        self.is_now("siren.siren", "on", 5)
        alarm = self.question(before)
        self.write("@walle:chat", "over", alarm)
        self.write(RESIDENT, "over", None)
        time.sleep(1)
        self.assertEqual(self.state("siren.siren")["state"], "on")
        self.write(RESIDENT, "over", alarm)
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
