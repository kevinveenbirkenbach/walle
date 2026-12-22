import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from scripts.home.walle_home import policy
from scripts.home.wizard import chat
from scripts.home.wizard.terminal import Stop

from .owner import Owner

HOME, WALLE, RESIDENT = "@home:example.org", "@walle:example.org", "@a:example.org"
ROOM = "!room:example.org"


class Server(BaseHTTPRequestHandler):
    encrypted = False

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
        self.server = f"http://127.0.0.1:{server.server_port}"

    def settle(self, *answers: str) -> tuple:
        real = chat.Matrix

        def nearby(_homeserver: str, token: str) -> chat.Matrix:
            return real(self.server, token)

        with mock.patch.object(chat, "Matrix", nearby):
            return chat.settle(Owner(*answers).terminal())

    def test_the_answers_become_a_valid_chat_section(self):
        start = ("yes", "https://matrix.example.org/", "good", WALLE, RESIDENT)
        settings, token = self.settle(*start, "nobody", "@b:example.org", "", ROOM)
        self.assertEqual(settings["residents"], [RESIDENT, "@b:example.org"])
        self.assertEqual(token, "good")
        self.assertEqual(policy._chat(settings).agent, WALLE)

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

    def test_a_server_without_tls_is_refused(self):
        with self.assertRaises(Stop):
            self.settle("yes", "http://matrix.example.org")


if __name__ == "__main__":
    unittest.main()
