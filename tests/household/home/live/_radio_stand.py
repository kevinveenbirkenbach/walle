import json

from scripts.household.home.wizard.hub import ensure_tools

from ._stand import HERE, ROOT, Stand

LIBRARY = "/usr/local/lib/python3.14/site-packages"
DRIVER = f"{LIBRARY}/zigpy_znp/zigbee/application.py"
LAMP, PLUG, SMOKE = (f"02:00:00:00:00:00:00:0{number}" for number in (1, 2, 3))
KINDS = {LAMP: "lamp", PLUG: "plug", SMOKE: "smoke"}


class RadioStand(Stand):
    components = (ROOT / "scripts" / "household" / "home" / "walle_home",)
    mounts = ("-v", f"{HERE}/_radio.py:{DRIVER}:ro")

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        for name in "abcde":
            stick = {"ieee": f"00:12:4b:00:00:00:00:0{name}", "network": None}
            (cls.config / f"stick-{name}").write_text(json.dumps(stick))
        air = {
            ieee: {"kind": kind, "nwk": 0, "network": None, "on": False}
            for ieee, kind in KINDS.items()
        }
        (cls.config / "air.json").write_text(json.dumps(air))
        cls.home = cls.start_home()
        cls.hub = cls.sign_in(cls.home)
        ensure_tools(cls.hub)

    def press(self, ieee: str) -> None:
        (self.config / "pressed").write_text(ieee)
