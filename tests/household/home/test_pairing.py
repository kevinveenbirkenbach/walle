import json
import tempfile
import unittest
import unittest.mock
from collections import deque
from pathlib import Path

from scripts.household.home.walle_home import policy
from scripts.household.home.wizard import hub as hubs
from scripts.household.home.wizard import pairing, stages
from scripts.household.home.wizard.book import Book
from scripts.household.home.wizard.hub import Hub, HubError

from .stubs._owner import BEFORE, KEPT, Owner

RECORDED = json.loads((Path(__file__).parent / "recorded" / "pairing.json").read_text())
LAMP = RECORDED["lamp"]["units"][0]["key"]
QUIET = {"from": "22:00", "to": "07:00"}
ENTITY = "config/entity_registry/update"
RADIO = ("radio", "no", "no", "1", "hall", "radio")
FAN = ("fan", "no", "no", "2", "hall", "fan")
READY = '{"id": 0, "answer": null}'


class Playback:
    def __init__(self, *names: str) -> None:
        """
        Args:
            names: the recordings to play, one for each time the network opens.
        """
        self.saved: dict[str, str] = {}
        self.switched: list[tuple[str, str]] = []
        self.open: list[int] = []
        self.dead = False
        self.device_name = ""
        self._names = list(names)
        self._events: deque[dict] = deque()
        self._units: list[dict] = []
        self.asked: list[tuple[str, dict]] = []

    def follow(self, _kind: str, duration: int) -> int:
        self.open.append(duration)
        if duration and (name := self._names.pop(0)) in RECORDED:
            self._events = deque(RECORDED[name]["events"])
            self._units = RECORDED[name]["units"]
        elif duration:
            self._events = deque(RECORDED["lamp"]["events"][:1] if name else [])
        return 1

    def event(self, _number: int, _seconds: float) -> dict | None:
        return self._events.popleft() if self._events else None

    def ask(self, kind: str, **values: str) -> object:
        self.asked.append((kind, values))
        if kind == ENTITY and self.device_name:
            label = f"{self.device_name} {values['name']}"
            self._units = [one | {"label": label} if one["switch"] == values["entity_id"] else one for one in self._units]
        if kind == "walle_home/units":
            return self._units
        if kind == "config/area_registry/create":
            return {"area_id": values["name"]}
        return []

    def rest(self, *_: object) -> dict:
        return {"state": "off"}

    def switch(self, entity_id: str, action: str) -> None:
        if self.dead:
            raise HubError("no answer")
        self.switched.append((entity_id, action))

    def save(self, name: str, text: str) -> None:
        self.saved[name] = text


class PairingTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.book = Book(Path(folder.name) / "policy.yml")
        self.book.begin(QUIET)
        waiting = unittest.mock.patch.object(pairing.time, "sleep")
        waiting.start()
        self.addCleanup(waiting.stop)

    def pair(self, hub: Playback, *answers: str) -> Owner:
        owner = Owner(*answers)
        pairing.Pairing(owner.terminal(), hub, self.book).run()
        self.assertEqual(owner.left, [])
        return owner

    def rule(self, key: str) -> str:
        return self.book.open().devices[key].rule

    def test_a_lamp_is_switched_there_and_back_before_it_gets_a_rule(self):
        hub = Playback("lamp")
        self.pair(hub, "yes", "yes", "1", "kitchen", "lamp", "no")
        self.assertEqual([action for _, action in hub.switched], ["on", "off"])
        self.assertEqual(self.rule(LAMP), "alone")
        self.assertEqual(hub.saved["policy.yml"], self.book.text)
        self.assertEqual(hub.open[-1], 0)

    def test_the_same_device_twice_keeps_its_line(self):
        self.pair(Playback("lamp"), "yes", "yes", "1", "kitchen", "lamp", "no")
        before = self.book.text
        hub = Playback("lamp again")
        self.pair(hub, "yes", "yes", "no")
        self.assertEqual(self.book.text, before)
        self.assertEqual(hub.switched, [])

    def test_the_same_device_can_get_another_name(self):
        self.pair(Playback("lamp"), "yes", "yes", "1", "kitchen", "lamp", "no")
        self.pair(
            Playback("lamp again"), "yes", "no", "yes", "3", "hall", "strip", "no"
        )
        self.assertEqual(len(self.book.open().devices), 1)
        self.assertEqual(self.rule(LAMP), "never")

    def test_the_rule_is_named_with_the_name_the_device_gets(self):
        whole = [RECORDED["lamp"]["units"][0] | {"label": "alarm clock"}]
        other = whole[0] | {"key": f"{LAMP}-2", "label": "lamp"}
        for units, answers, rule in (
            (whole, (), "alone"),
            ([*whole, other], ("yes", "1", "hall", "lamp"), "never"),
        ):
            recorded = RECORDED | {"lamp": RECORDED["lamp"] | {"units": units}}
            with self.subTest(rule), unittest.mock.patch.dict(RECORDED, recorded):
                self.book.begin(QUIET)
                owner = self.pair(
                    Playback("lamp"), "yes", "yes", "1", "hall", "clock", *answers, "no"
                )
                self.assertIn(f"rule {rule}.", " ".join(owner.lines))

    def test_a_renamed_channel_is_judged_by_the_name_it_has_now(self):
        lamp = RECORDED["lamp"]["units"][0]
        hub = Playback()
        hub.device_name = "Front door"
        hub._units = [
            lamp | {"key": one, "switch": f"light.{one}", "label": f"Front door {one}", "maker": f"relay {one}", "aliases": [one]}
            for one in ("one", "two")
        ]
        self.assertIn("rule alone.", self.name_the_first_channel(hub)[-1])

    def name_the_first_channel(self, hub):
        owner = Owner("yes", "1", "hall", "lamp")
        pairing.Pairing(owner.terminal(), hub, self.book).introduce(hub._units[0])
        self.assertEqual(owner.left, [])
        return owner.lines

    def test_a_channel_that_is_switched_off_meanwhile_gets_a_sentence(self):
        lamp = RECORDED["lamp"]["units"][0]
        hub = Playback()
        hub._units = [lamp | {"key": one, "switch": f"light.{one}", "aliases": [one]} for one in ("one", "two")]
        ask = hub.ask

        def switched_off(kind: str, **values: str) -> object:
            answer = ask(kind, **values)
            if kind == ENTITY:
                hub._units = [one for one in hub._units if one["key"] != "one"]
            return answer

        hub.ask = switched_off
        self.assertIn("Saved: lamp in hall", " ".join(self.name_the_first_channel(hub)))
        self.assertEqual(self.book.open().devices["one"].name, "lamp")

    def test_a_lamp_that_does_not_answer_stays_on_ask(self):
        hub = Playback("lamp")
        hub.dead = True
        self.pair(hub, "yes", "no", "no", "kitchen", "lamp", "no")
        self.assertEqual(self.rule(LAMP), "ask")

    def test_a_socket_is_never_switched_before_the_owner_says_what_is_in_it(self):
        plug = RECORDED["plug"]["units"][-1]["key"]
        for plugged, more, rule in (
            ("", (), "ask"),
            ("clothes iron", (), "never"),
            ("little box", ("yes",), "never"),
            ("Beamer", ("1",), "alone"),
        ):
            with self.subTest(plugged):
                hub = Playback("plug")
                known = ("no",) if plug in self.book.open().devices else ()
                self.pair(hub, "yes", *known, plugged, *more, "room", "plug", "no")
                self.assertEqual(self.rule(plug), rule)
                self.assertEqual(hub.switched, [])

    def test_what_must_be_on_and_what_it_draws_are_never_lost_silently(self):
        for name, before, answers, *after in KEPT:
            key = RECORDED[name]["units"][-1]["key"]
            with self.subTest(before=before, answers=answers):
                self.book.begin(QUIET)
                self.book.put(key, BEFORE | before, [])
                answers = ("yes", "no", *answers, "cellar", "socket", "no")
                self.pair(Playback(name), *answers)
                line = self.book.open().devices[key]
                self.assertEqual([line.guard, line.standby], after)

    def test_a_new_key_loses_no_protection_silently(self):
        unit = RECORDED["plug"]["units"][-1]
        for before, answers, *after in (one[1:] for one in KEPT if one[0] == "plug"):
            with self.subTest(before=before, answers=answers):
                self.book.begin(QUIET)
                self.book.put("old", BEFORE | before, [])
                hub = Playback()
                hub._units = [unit | {"aliases": ["old"]}]
                owner = Owner(*answers, "cellar", "socket")
                pairing.Pairing(owner.terminal(), hub, self.book).introduce(hub._units[0])
                self.assertEqual(owner.left, [])
                devices = self.book.open().devices
                self.assertEqual(list(devices), [unit["key"]])
                line = devices[unit["key"]]
                self.assertEqual([line.guard, line.standby], after)

    def test_a_name_that_is_taken_is_asked_again(self):
        self.pair(Playback("lamp"), "yes", "yes", "1", "kitchen", "lamp", "no")
        again = ("kitchen", "lamp", "kitchen", "smoke")
        self.pair(Playback("smoke"), "yes", "yes", *again, "no")
        self.assertEqual(len(self.book.open().devices), 2)

    def test_nothing_is_written_when_nothing_comes_or_it_falls_asleep(self):
        before = self.book.text
        quiet = self.pair(Playback(""), "yes", "no")
        asleep = self.pair(Playback("only the first event"), "yes", "no")
        self.assertEqual(self.book.text, before)
        self.assertNotEqual(quiet.lines, asleep.lines)

    def test_a_name_that_means_something_hot_is_never_and_the_owner_hears_it(self):
        owner = self.pair(Playback("lamp"), "yes", "yes", "1", "kitchen", "oven", "no")
        self.assertIn("rule never", owner.lines[-2])
        light = Playback("lamp again")
        self.pair(light, "yes", "no", "yes", "1", "kitchen", "oven light", "no")
        entry = self.book.open().devices[LAMP]
        rule = policy.rule_for("lamp", False, "lamp", "lamp", entry)
        self.assertEqual(rule, "alone")

    def test_a_relay_at_a_door_is_never_switched_and_never_shown(self):
        plug = RECORDED["plug"]["units"][-1]["key"]
        for plugged in ("Türöffner", "garage door"):
            with self.subTest(plugged):
                hub = Playback("plug")
                known = ("no",) if plug in self.book.open().devices else ()
                owner = self.pair(hub, "yes", *known, plugged, "hall", "relay", "no")
                self.assertEqual(self.rule(plug), "never")
                self.assertIn("rule never", owner.lines[-2])
                self.assertEqual(hub.switched, [])

    def named(self, unit: dict, *answers: str) -> tuple[Playback, Owner]:
        hub, owner = Playback(), Owner(*answers)
        hub._units = [unit]
        pairing.Pairing(owner.terminal(), hub, self.book).introduce(unit)
        self.assertEqual(owner.left, [])
        return hub, owner

    def test_a_makers_name_that_means_something_hot_or_a_door_is_never(self):
        for number, maker in enumerate(("Heater Plug", "Door Opener")):
            for unit in RECORDED["plug"]["units"]:
                key = f"{unit['kind']} {number}"
                with self.subTest(key):
                    hub, owner = self.named(
                        unit | {"key": key, "maker": maker}, "hall", key
                    )
                    self.assertEqual(self.rule(key), "never")
                    self.assertEqual(owner.lines[-1], f"Saved: {key} in hall, rule never.")
                    self.assertEqual(hub.switched, [])

    def test_a_known_device_is_shown_with_the_rule_that_really_holds(self):
        line = {"name": "Garagentor", "room": "hall", "rule": "alone"}
        for unit in RECORDED["plug"]["units"]:
            self.book.put(unit["key"], line | {"room": unit["kind"]}, [])
            with self.subTest(unit["kind"]):
                _, owner = self.named(unit, "yes")
                self.assertEqual(owner.lines[0], f"I know it: {line['name']} in {unit['kind']}, rule never.")

    def test_a_device_that_did_not_come_over_the_stick_gets_a_name_and_a_rule(self):
        hub = Playback()
        hub._units = RECORDED["smoke"]["units"][:1]
        owner = Owner("yes", "yes", "2", "hall", "lamp", "yes", "1", "no")
        owner.left += ["yes", "3", "hall", "lamp", "no"]
        pairing.Pairing(owner.terminal(), hub, self.book).others()
        self.assertEqual(owner.left, [])
        self.assertEqual(self.rule(LAMP), "never")

    def halves(self) -> list[dict]:
        socket = RECORDED["plug"]["units"][1]
        both = ("one", "two")
        return [
            socket
            | {"key": half, "switch": f"switch.{half}", "aliases": [*both, "old"]}
            for half in both
        ]

    def test_a_double_socket_keeps_two_names_and_its_old_rule_until_then(self):
        self.book.put("old", {"name": "iron", "room": "hall", "rule": "never"}, [])
        hub = Playback()
        hub._units = self.halves()
        wizard = pairing.Pairing(Owner(*RADIO, *FAN).terminal(), hub, self.book)
        wizard.introduce(hub._units[0])
        self.assertEqual(self.rule("old"), "never")
        wizard.introduce(hub._units[1])
        self.assertEqual(set(self.book.open().devices), {"one", "two"})
        names = [v["name"] for kind, v in hub.asked if kind == ENTITY]
        self.assertEqual(names, ["radio", "fan"])
        self.assertNotIn("name_by_user", [key for _, v in hub.asked for key in v])


class StagesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.book = Book(self.folder / "policy.yml")

    def work(self, hub: Playback, *answers: str) -> stages.Stages:
        self.owner = Owner(*answers)
        safe = unittest.mock.Mock(read=Path.read_text, write=Path.write_text)
        return stages.Stages(self.owner.terminal(), hub, self.book, safe)

    def network(self, key: str) -> str:
        info = {"network_key": {"key": key}, "extended_pan_id": "1"}
        return json.dumps({"network_info": info})

    def test_the_saved_network_is_never_replaced_by_another_one(self):
        saved = self.folder / "zigbee-network.json"
        for fresh, kept in (("a", "a"), ("b", "a")):
            saved.write_text(self.network("a"))
            work = self.work(Playback())
            with (
                self.subTest(fresh),
                unittest.mock.patch.object(
                    stages.zigbee, "save", return_value=self.network(fresh)
                ),
            ):
                if fresh == kept:
                    work._keep_network()
                else:
                    self.assertRaises(stages.Stop, work._keep_network)
                self.assertEqual(saved.read_text(), self.network(kept))

    def test_a_new_home_assistant_gets_the_saved_network_back(self):
        zigbee = stages.zigbee
        for there, saved, called in (
            ([], None, "form"),
            ([], "old", "restore"),
            ([{"state": "loaded"}], "old", None),
        ):
            with (
                self.subTest(called),
                unittest.mock.patch.object(zigbee, "entries_of", return_value=there),
                unittest.mock.patch.object(zigbee, "form") as form,
                unittest.mock.patch.object(zigbee, "restore") as restore,
            ):
                zigbee.begin(unittest.mock.Mock(), "/dev/zigbee", saved)
                self.assertEqual(form.called, called == "form")
                self.assertEqual(restore.called, called == "restore")

    def test_one_dead_siren_does_not_leave_the_other_one_ringing(self):
        hub, done = Playback(), []

        def switch(entity_id: str, action: str) -> None:
            if entity_id == "siren.dead":
                raise HubError("no answer")
            done.append(action)

        with (
            unittest.mock.patch.object(hub, "switch", switch),
            unittest.mock.patch.object(stages.time, "sleep"),
        ):
            self.work(hub)._ring(["siren.dead", "siren.good"])
        self.assertEqual(done, ["on", "off"])

    def test_a_tool_server_of_the_owner_is_not_deleted(self):
        ours, theirs = [{"state": "loaded"}], [{"title": "Assist", "entry_id": "1"}]
        hub = unittest.mock.Mock()
        found = {"walle_home": ours, "mcp_server": theirs}
        with unittest.mock.patch.object(
            hubs, "entries_of", side_effect=lambda _hub, domain: found[domain]
        ):
            self.assertRaisesRegex(HubError, "Assist", hubs.ensure_tools, hub)
        hub.rest.assert_not_called()

    def test_the_chat_is_asked_again_when_its_token_could_not_be_kept(self):
        self.book.begin(QUIET)
        self.book.open()
        work = self.work(Playback())
        settings = {"homeserver": "https://a", "room": "!a:a", "agent": "@w:a"}
        settle = unittest.mock.Mock(return_value=(settings | {"residents": ["@r:a"]}, "token"))
        with (
            unittest.mock.patch.object(stages.chat, "settle", settle),
            unittest.mock.patch.object(
                work._secrets, "matrix", side_effect=stages.Stop("no vault")
            ),
        ):
            self.assertRaises(stages.Stop, work._chat)
        self.assertIsNone(self.book.open().chat)

    def test_who_may_say_yes_can_be_changed_later(self):
        self.book.begin(QUIET)
        talk = {"homeserver": "https://a", "room": "!a:a", "agent": "@w:a"}
        self.book.talk(talk | {"residents": ["@r:a"]})
        fresh = unittest.mock.Mock(return_value=talk | {"residents": ["@s:a"]})
        for keep, now in (("yes", "@r:a"), ("no", "@s:a")):
            work = self.work(Playback(), keep)
            with self.subTest(keep), unittest.mock.patch.object(stages.chat, "others", fresh):
                work._people(self.book.open().chat, "token")
                self.assertEqual(self.book.open().chat.residents, {now})
                self.assertEqual(self.owner.left, [])

    def test_a_chat_that_does_not_work_is_asked_again(self):
        self.book.begin(QUIET)
        talk = {"homeserver": "https://8.8.8.8", "room": "!a:a", "agent": "@w:a"}
        talk |= {"residents": ["@r:a"]}
        self.book.talk(talk)
        hub = unittest.mock.Mock(ask=unittest.mock.Mock(side_effect=[HubError("refused"), None]))
        work = self.work(hub, "yes", "yes")
        settle = unittest.mock.Mock(return_value=(talk | {"room": "!b:a"}, "new"))
        with (
            unittest.mock.patch.object(stages.chat, "settle", settle),
            unittest.mock.patch.object(stages.time, "sleep"),
            unittest.mock.patch.object(work, "_secrets") as secrets,
        ):
            work._greet()
        secrets.matrix.assert_called_once_with("new")
        self.assertEqual(self.book.open().chat.room, "!b:a")
        self.assertEqual(self.owner.left, [])

    def test_a_home_without_lamps_can_switch_on_its_sockets(self):
        self.book.begin(QUIET)
        hub = Playback()
        hub._units = RECORDED["plug"]["units"][1:]
        self.work(hub, "yes", "yes")._next_stage()
        self.assertEqual(self.book.open().stages, {"lamps": True, "sockets": True})

    def test_home_assistant_gets_the_time_zone_of_the_flat(self):
        for now, answers in (("UTC", ["Berlin", "Europe/Berlin"]), ("Europe/Rome", [])):
            hub = unittest.mock.Mock(ask=unittest.mock.Mock(return_value={"time_zone": now}))
            self.work(hub, *answers)._zone()
            self.assertEqual(self.owner.left, [])
            set_to = [call.kwargs for call in hub.ask.call_args_list if call.kwargs]
            self.assertEqual(set_to, [{"time_zone": answers[1]}] if answers else [])

    def test_no_device_is_paired_into_another_network_than_the_saved_one(self):
        self.book.begin(QUIET)
        (self.folder / "zigbee-network.json").write_text(self.network("a"))
        work = self.work(unittest.mock.MagicMock())
        with (
            unittest.mock.patch.object(work, "sign_in"),
            unittest.mock.patch.object(work, "_chat"),
            unittest.mock.patch.object(work, "_zone"),
            unittest.mock.patch.object(work, "_save"),
            unittest.mock.patch.object(stages.zigbee, "ready", return_value=True),
            unittest.mock.patch.object(stages.zigbee, "save", return_value=self.network("b")),
            unittest.mock.patch.object(stages, "Pairing") as wizard,
        ):
            self.assertRaises(stages.Stop, work.run)
        wizard.return_value.run.assert_not_called()

    def test_the_wizard_goes_on_when_the_home_network_cannot_be_searched(self):
        stop = stages.Stop("avahi-browse is missing")
        with unittest.mock.patch.object(stages.lan, "look", side_effect=stop):
            self.work(Playback(), "yes")._look_around()
        self.assertEqual(self.owner.left, [])


class HubTest(unittest.TestCase):
    def test_an_answer_that_cannot_be_read_is_not_called_a_lost_connection(self):
        with Hub(["sh", "-c", f"echo '{READY}'; echo Traceback; read -r question"]) as hub, self.assertRaises(HubError) as caught:
            hub.rest("GET", "/api", None)
        self.assertIn("cannot be read", str(caught.exception))

    def test_a_connection_that_ends_is_called_one(self):
        with Hub(["sh", "-c", f"echo '{READY}'; read -r question"]) as hub, self.assertRaises(HubError) as caught:
            hub.rest("GET", "/api", None)
        self.assertIn("the connection to Home Assistant ended", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
