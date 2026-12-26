import json
import threading
import time

from scripts.household.home.wizard import zigbee
from scripts.household.home.wizard.book import Book
from scripts.household.home.wizard.hub import ENTRIES, entries_of
from scripts.household.home.wizard.pairing import Pairing

from ..stubs._owner import Owner
from ._radio_stand import KINDS, LAMP, PLUG, SMOKE, RadioStand
from ._stand import until


class ZigbeeTest(RadioStand):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.book = Book(cls.folder / "policy.yml")
        cls.book.begin({"from": "22:00", "to": "07:00"})
        cls.hub.save("policy.yml", cls.book.text)
        zigbee.form(cls.hub, "/config/stick-a")

    def lamp_is(self, state: bool) -> None:
        air = json.loads((self.config / "air.json").read_text())
        self.assertEqual(air[LAMP]["on"], state)

    def pair(self, ieee: str, answers: list[str]) -> str:
        owner = Owner("yes", *answers, "no")
        pressing = threading.Timer(2, self.press, [ieee])
        pressing.start()
        Pairing(owner.terminal(), self.hub, self.book).run()
        pressing.join()
        print("\n" + "\n".join(owner.lines))
        return "\n".join(owner.lines)

    def test_devices_are_paired_and_the_network_survives_a_broken_stick(self) -> None:
        with self.subTest("a lamp is paired, switched once and named"):
            self.pair(LAMP, ["yes", "1", "kitchen", "lamp"])
            self.assertEqual(self.book.open().devices[f"zha:{LAMP}"].rule, "alone")
        with self.subTest("a socket with something hot is never switched"):
            self.pair(PLUG, ["iron", "bedroom", "corner"])
            self.assertEqual(self.book.open().devices[f"zha:{PLUG}"].rule, "never")
        with self.subTest("a smoke sensor is paired"):
            self.pair(SMOKE, ["yes", "hall", "smoke"])
            self.assertIn(f"zha:{SMOKE}", self.book.open().devices)
        with self.subTest("the same device twice keeps its line"):
            before = self.book.text
            self.pair(LAMP, ["yes"])
            self.assertEqual(self.book.text, before)
        with self.subTest("the lamp keeps working by hand"):
            self.by_hand()
            self.shown("on")
        saved = zigbee.save(self.hub)
        (self.config / "stick-a").unlink()
        with self.subTest("the saved network on a new stick reaches the lamp"):
            zigbee.restore(self.hub, "/config/stick-b", saved)
            self.switch_lamp("off")
            self.lamp_is(False)
        (self.config / "stick-b").unlink()
        with self.subTest("a stick with a new network does not hear the lamp"):
            self.forget_everything()
            self.by_hand()
            self.lamp_is(True)
            self.assertNotIn(f"zha:{LAMP}", self.answering())
        (self.config / "stick-c").unlink()
        with self.subTest("the lamp comes back unpaired as soon as it speaks"):
            zigbee.restore(self.hub, "/config/stick-d", saved)
            self.by_hand()
            until("the return of the lamp", 60, self.answering)
            self.switch_lamp("on")
            self.lamp_is(True)
        (self.config / "stick-d").unlink()
        with self.subTest("a Home Assistant without Zigbee gets the network back"):
            entry = entries_of(self.hub, "zha")[0]["entry_id"]
            self.hub.rest("DELETE", f"{ENTRIES}/{entry}", None)
            zigbee.begin(self.hub, "/config/stick-e", saved)
            self.assertTrue(zigbee.same(zigbee.save(self.hub), saved))
            self.by_hand()
            until("the return of the lamp", 60, self.answering)
            self.switch_lamp("off")
            self.lamp_is(False)

    def by_hand(self) -> None:
        (self.config / "by-hand").write_text(LAMP)
        time.sleep(1)

    def lamp(self) -> str:
        units = self.hub.ask("walle_home/units")
        return next(u["switch"] for u in units if u["key"] == f"zha:{LAMP}")

    def shown(self, state: str) -> None:
        found = self.hub.rest("GET", f"/api/states/{self.lamp()}", None)
        self.assertEqual(found["state"], state)

    def answering(self) -> set[str]:
        return {
            f"zha:{device['ieee']}"
            for device in self.hub.ask("zha/devices")
            if device["ieee"] in KINDS and device["available"]
        }

    def switch_lamp(self, action: str) -> None:
        self.hub.switch(self.lamp(), action)

    def forget_everything(self) -> None:
        entry = entries_of(self.hub, "zha")[0]["entry_id"]
        self.hub.rest("POST", f"{ENTRIES}/{entry}/reload", None)
        first = self.hub.rest("POST", zigbee.OPTIONS, {"handler": entry})
        walk = zigbee._Walk(self.hub, "/config/stick-c", None)
        walk._wanted = (
            "intent_reconfigure",
            "migration_strategy_advanced",
            "form_initial_network",
        )
        walk.run(zigbee.OPTIONS, first)
