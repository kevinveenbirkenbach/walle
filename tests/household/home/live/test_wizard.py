import threading
from pathlib import Path
from unittest import mock

from scripts.household.home.wizard import lan, stages
from scripts.household.home.wizard.book import Book

from ..stubs._owner import Owner
from ._radio_stand import LAMP, RadioStand

LISTING = Path(__file__).parent.parent / "recorded" / "lan.txt"


class Plain:
    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def write(self, path: Path, text: str) -> None:
        path.write_text(text, encoding="utf-8")


class WizardTest(RadioStand):
    def test_a_beginner_gets_from_an_empty_home_to_a_lamp_walle_may_switch(self):
        night, chat = ("22:00", "07:00", "Europe/Berlin"), ("no",)
        pair, rename = ("yes", "yes", "1", "kitchen", "lamp", "no"), ("no",)
        stage, look_around = ("yes",), ("yes", "no", "no", "no")
        owner = Owner("owner", "secret", *night, *chat, *pair, *rename)
        owner.left += [*stage, *look_around]
        book = Book(self.folder / "policy.yml")
        with (
            mock.patch.object(stages, "PORT", "/config/stick-a"),
            mock.patch.object(lan, "look", LISTING.read_text),
            mock.patch.object(self.hub, "login"),
        ):
            work = stages.Stages(owner.terminal(), self.hub, book, Plain())
            pressing = threading.Timer(25, self.press, [LAMP])
            pressing.start()
            work.run()
        print("\n" + "\n".join(owner.lines))
        self.assertEqual(owner.left, [])
        self.assertEqual(self.hub.ask("get_config")["time_zone"], "Europe/Berlin")
        policy = book.open()
        self.assertEqual(policy.devices[f"zha:{LAMP}"].rule, "alone")
        self.assertEqual(policy.stages, {"lamps": True, "sockets": False})
        self.assertIn("network_key", (self.folder / "zigbee-network.json").read_text())
