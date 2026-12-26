import json
import tempfile
import threading
import unittest
import unittest.mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar

from scripts.household.home.walle_home import policy
from scripts.household.home.wizard import chat, lan
from scripts.household.home.wizard.hub import HubError
from scripts.household.home.wizard.terminal import Stop

from .stubs._owner import Owner

HOME, WALLE, RESIDENT = "@home:example.org", "@walle:example.org", "@a:example.org"
ROOM = "!room:example.org"


class Server(BaseHTTPRequestHandler):
    encrypted = False
    room: ClassVar[dict[str, dict]] = {}
    members: ClassVar[set[str]] = {WALLE, RESIDENT, "@b:example.org"}

    def _answer(self, code: int, body: dict) -> None:
        text = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        self.wfile.write(text)

    def do_GET(self) -> None:
        if self.headers["Authorization"] != "Bearer good":
            self._answer(401, {})
        elif self.path.endswith("/account/whoami"):
            self._answer(200, {"user_id": HOME})
        elif self.path.endswith("/joined_members"):
            self._answer(200, {"joined": dict.fromkeys(self.members, {})})
        elif (kind := self.path.rpartition("/")[2].partition("?")[0]) in self.room:
            self._answer(200, type(self).room[kind])
        elif self.path.endswith("/m.room.encryption") and type(self).encrypted:
            self._answer(200, {"algorithm": "x"})
        else:
            self._answer(404, {})

    def do_POST(self) -> None:
        self._answer(200, {"room_id": ROOM})

    def log_message(self, *_: object) -> None:
        return


class ChatTest(unittest.TestCase):
    def setUp(self):
        server = HTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(setattr, Server, "encrypted", False)
        self.addCleanup(setattr, Server, "room", {})
        self.server = f"http://127.0.0.1:{server.server_port}"

    def near(self) -> unittest.mock.Mock:
        real = chat.Matrix

        def nearby(_homeserver: str, token: str) -> chat.Matrix:
            return real(self.server, token)

        return unittest.mock.patch.object(chat, "Matrix", nearby)

    def settle(self, *answers: str) -> tuple:
        with self.near():
            return chat.settle(Owner(*answers).terminal())

    def test_the_answers_become_a_valid_chat_section(self):
        start = ("yes", "https://matrix.example.org/", "good", WALLE, RESIDENT)
        settings, token = self.settle(*start, "nobody", "@b:example.org", "", ROOM)
        self.assertEqual(settings["residents"], [RESIDENT, "@b:example.org"])
        self.assertEqual(token, "good")
        self.assertEqual(policy._chat(settings).agent, WALLE)

    def test_a_name_that_is_not_in_the_room_needs_a_second_look(self):
        start = ("yes", "https://matrix.example.org", "good", WALLE)
        typo = (*start, "@aa:example.org", "", ROOM)
        with self.assertRaises(Stop):
            self.settle(*typo, "no")
        self.assertEqual(self.settle(*typo, "yes")[1], "good")

    def test_the_people_who_may_say_yes_can_be_changed_alone(self):
        before = policy.Chat(
            "https://matrix.example.org", ROOM, WALLE, frozenset({RESIDENT})
        )
        with self.near():
            after = chat.others(Owner("@b:example.org", "").terminal(), before, "good")
            for wrong in (WALLE, HOME):
                with self.subTest(wrong), self.assertRaises(Stop):
                    chat.others(Owner(wrong, "").terminal(), before, "good")
        self.assertEqual(policy._chat(after).residents, {"@b:example.org"})
        self.assertEqual((after["room"], after["agent"]), (ROOM, WALLE))

    def test_without_a_chat_nothing_is_set(self):
        self.assertEqual(self.settle("no"), (None, None))

    def test_walle_cannot_be_the_one_who_says_yes(self):
        start = ("yes", "https://matrix.example.org", "good")
        for people in ((WALLE, WALLE), (HOME, RESIDENT), (WALLE, HOME)):
            with self.subTest(people), self.assertRaises(Stop):
                self.settle(*start, *people, "", ROOM)

    def test_an_encrypted_room_and_a_wrong_token_are_refused(self):
        people = (WALLE, RESIDENT, "", ROOM)
        with self.assertRaises(Stop):
            self.settle("yes", "https://matrix.example.org", "bad", *people)
        Server.encrypted = True
        with self.assertRaises(Stop):
            self.settle("yes", "https://matrix.example.org", "good", *people)

    def test_a_room_that_walle_or_anybody_rules_is_refused(self):
        start = ("yes", "https://matrix.example.org", "good", WALLE, RESIDENT, "", ROOM)
        for room, good in (
            ({"m.room.join_rules": {"join_rule": "public"}}, False),
            ({"m.room.power_levels": {"users": {WALLE: 100}}}, False),
            ({"m.room.power_levels": {"users_default": 50}}, False),
            ({"m.room.create": {"sender": WALLE, "content": {}}}, False),
            ({"m.room.create": {"additional_creators": [WALLE]}}, False),
            ({"m.room.create": {"sender": RESIDENT, "content": {}}}, True),
            ({"m.room.power_levels": {"users": {WALLE: 0}, "kick": 0}}, False),
            ({"m.room.power_levels": {"users": {RESIDENT: 100}}}, True),
        ):
            Server.room = room
            with self.subTest(room):
                if good:
                    self.assertEqual(self.settle(*start)[1], "good")
                    continue
                with self.assertRaises(Stop):
                    self.settle(*start)

    def test_a_server_without_tls_is_refused(self):
        with self.assertRaises(Stop):
            self.settle("yes", "http://matrix.example.org")

    def greet(self, hub: unittest.mock.Mock, server: str, *answers: str) -> list[dict]:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        ways, owner = Path(folder.name) / "lan.yml", Owner(*answers)
        chat.greet(owner.terminal(), hub, server, ways)
        self.assertEqual(owner.left, [])
        return lan.allowed(ways)

    def test_the_way_to_a_chat_server_at_home_is_opened_only_when_it_fails(self):
        here = "https://192.168.244.99:8448"
        self.assertEqual(self.greet(unittest.mock.Mock(), here, "yes"), [])
        broken = unittest.mock.Mock(ask=unittest.mock.Mock(side_effect=HubError("no answer")))
        self.assertEqual(
            self.greet(broken, here),
            [{"cidr": "192.168.244.99/32", "proto": "tcp", "port": 8448}],
        )
        self.assertEqual(self.greet(broken, "https://8.8.8.8"), [])


if __name__ == "__main__":
    unittest.main()
