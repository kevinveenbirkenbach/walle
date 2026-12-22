import json
import tempfile
import unittest
from collections import deque
from pathlib import Path
from unittest import mock

from scripts.home.wizard import pairing
from scripts.home.wizard.book import Book
from scripts.home.wizard.hub import HubError

from .owner import Owner

RECORDED = json.loads(
    (Path(__file__).parent / "recorded" / "pairing.json").read_text()
)
LAMP = RECORDED["lamp"]["units"][0]["key"]
QUIET = {"from": "22:00", "to": "07:00"}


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
        self._names = list(names)
        self._events: deque[dict] = deque()
        self._units: list[dict] = []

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
        waiting = mock.patch.object(pairing.time, "sleep")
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
        ):
            with self.subTest(plugged):
                hub = Playback("plug")
                known = ("no",) if plug in self.book.open().devices else ()
                self.pair(hub, "yes", *known, plugged, *more, "room", "plug", "no")
                self.assertEqual(self.rule(plug), rule)
                self.assertEqual(hub.switched, [])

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


if __name__ == "__main__":
    unittest.main()
