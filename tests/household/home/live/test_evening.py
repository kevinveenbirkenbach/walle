import json
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from scripts.household.home.wizard.hub import ENTRIES, Hub, entries_of

from ._stand import OWNER, PASSWORD, RESIDENT, docker, until
from .test_flat import DEVICES, Flat

MINUTE = 60
FREEZER, KETTLE, PROJECTOR = "spare-switch", "oven-switch", "plug-switch"
LAMP = "lamp-light"
EVENING = {key: DEVICES[key] for key in ("flat:lamp", "flat:smoke", "flat:water")} | {
    "flat:spare": {
        "name": "freezer",
        "room": "cellar",
        "rule": "never",
        "plugged_in": "freezer",
        "hot": False,
        "guard": "must be on",
    },
    "flat:oven": {"name": "kettle", "room": "kitchen", "rule": "never"},
    "flat:plug": {
        "name": "projector",
        "room": "office",
        "rule": "alone",
        "plugged_in": "projector",
        "hot": False,
        "standby": 5,
    },
}


class OneEvening(Flat):
    def setUp(self) -> None:
        self.told: list[str] = []
        now = datetime.now(ZoneInfo(self.hub.ask("get_config")["time_zone"]))
        end = now - timedelta(minutes=1)
        quiet = {"from": f"{now:%H:%M}", "to": f"{end:%H:%M}"}
        self.rules(devices=EVENING, quiet=quiet)

    def new(self) -> list[str]:
        whole = self.heard()
        fresh, self.told = whole[len(self.told) :], whole
        return fresh

    def orders(self) -> list[str]:
        path = self.config / "flat-orders"
        return path.read_text().splitlines() if path.exists() else []

    def says(self, what: str, minutes: float) -> str:
        until(what, minutes * MINUTE, lambda: len(self.heard()) > len(self.told))
        [line] = self.new()
        return line

    def power_cut(self, **after: str) -> None:
        docker("kill", self.home)
        self.stands(after)
        docker("start", self.home)
        self.wait_for_home(self.home)
        type(self).hub = Hub(["docker", "exec", "-i", self.home, "python3"])
        self.addClassCleanup(self.hub.close)
        self.hub.login(OWNER, PASSWORD)

    def stands(self, states: dict[str, str]) -> None:
        text = json.dumps({key.replace("_", "-"): on for key, on in states.items()})
        (self.config / "flat-states.json").write_text(text)

    def reload(self) -> None:
        [entry] = entries_of(self.hub, "flat")
        self.hub.rest("POST", f"{ENTRIES}/{entry['entry_id']}/reload", {})

    def test_an_evening_with_a_power_cut_and_a_lost_stick(self) -> None:
        self.flat("show", key=FREEZER, state="on")
        self.flat("show", key=LAMP, state="on")
        for part in (
            self.a_silent_lamp,
            self.a_power_cut,
            self.a_hot_projector,
            self.a_lost_stick,
        ):
            before = len(self.orders())
            with self.subTest(part.__name__):
                self.assertEqual(part(), self.orders()[before:])
        print("\n--- every message of the evening\n" + "\n".join(self.heard()))
        print("\n--- every order that reached a device\n" + "\n".join(self.orders()))

    def a_silent_lamp(self) -> list[str]:
        self.addCleanup(self.flat, "cut", key=LAMP, broken=False)
        self.flat("cut", key=LAMP, broken=True)
        answer = self.walle("switch", "kitchen", "lamp", "on")
        self.assertEqual((answer["result"], answer["state"]), ("sent", "unknown"))
        self.flat("cut", key=LAMP, broken=False)
        answer = self.walle("switch", "kitchen", "lamp", "on")
        self.assertEqual(answer["result"], "done")
        self.assertEqual(self.new(), [])
        return [f"{LAMP} on"] * 2

    def a_power_cut(self) -> list[str]:
        self.power_cut(oven_switch="on", spare_switch="off")
        self.assertIn("kitchen", self.says("the message about the kettle", 4))
        self.assertIn("cellar", self.says("the message about the freezer", 7))
        time.sleep(2 * MINUTE)
        self.assertEqual(self.new(), [])
        self.flat("show", key=FREEZER, state="on")
        self.assertIn("cellar", self.says("the end of it", 7))
        return []

    def a_hot_projector(self) -> list[str]:
        self.flat("show", key=PROJECTOR, state="on")
        self.flat("show", key="plug-power", state="240")
        answer = self.walle("switch", "office", "projector", "off")
        self.assertEqual(answer["result"], "refused")
        self.assertEqual(self.new(), [])
        for power, result in (("240", "refused"), ("2", "done")):
            self.flat("show", key="plug-power", state="2")
            asked = self.walle("switch", "office", "projector", "off")
            self.says("the question", 1)
            self.flat("show", key="plug-power", state=power)
            self.write(RESIDENT, "yes", list(self.notes())[-1])
            answer = self.walle("check", asked["request"], "--wait", "20")
            self.assertEqual(answer["result"], result)
            self.says("what became of it", 1)
        return [f"{PROJECTOR} off"]

    def a_lost_stick(self) -> list[str]:
        begin = time.monotonic()
        self.stands({KETTLE: "on", FREEZER: "on"})
        (self.config / "flat-pulled").touch()
        self.reload()
        self.assertIn("cellar", self.says("the message about the freezer", 7))
        self.assertIn("2", self.says("the message about the stick", 7))
        print(f"\nthe stick was told after {time.monotonic() - begin:.0f} s")
        (self.config / "flat-pulled").unlink()
        self.reload()
        self.assertIn("cellar", self.says("the freezer is back", 7))
        time.sleep(2 * MINUTE)
        self.assertEqual(self.new(), [])
        return []
