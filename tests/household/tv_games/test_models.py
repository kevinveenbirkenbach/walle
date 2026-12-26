from __future__ import annotations

import json
import shutil
import tempfile
import threading
import unittest
import unittest.mock
from datetime import UTC, datetime, timedelta
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from tvgames import models

SOON = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
NEVER = "2318-01-01T00:00:00.123456789Z"


class FakeAI(BaseHTTPRequestHandler):
    def log_message(self, *_words):
        pass

    def answer(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.answer(200, {"models": [{"name": name, "expires_at": until} for name, until in self.server.memory.items()]})

    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.asked.append((self.path, asked))
        name = asked["model"]
        if self.path == "/api/generate" and name.startswith("embed") and asked.get("keep_alive") != 0:
            self.answer(400, {"error": "does not support generate"})
            return
        if asked.get("keep_alive") == 0:
            self.server.memory.pop(name, None)
        else:
            self.server.memory[name] = NEVER if asked.get("keep_alive") == -1 else SOON
        self.answer(200, {})


class ModelTest(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeAI)
        self.server.memory, self.server.asked = {}, []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.lines = []

    def idle(self):
        pass

    def run_watch(self, rounds, during):
        left = list(rounds)

        def rest(_seconds):
            inside.append(dict(self.server.memory))
            during()

        inside = []
        models.watch(self.base, lambda: left.pop(0) if left else False, rest, self.lines.append)
        return inside

    def test_every_model_leaves_and_comes_back_as_it_was(self):
        self.server.memory.update({"chat": NEVER, "embed": NEVER, "voice": SOON})
        self.assertEqual(self.run_watch([True], self.idle), [{}])
        self.assertEqual(self.server.memory, {"chat": NEVER, "embed": NEVER, "voice": SOON})

    def test_a_model_somebody_asked_during_the_game_leaves_again_and_is_logged_once(self):
        self.server.memory["chat"] = NEVER
        inside = self.run_watch([True, True, True], lambda: self.server.memory.update(chat=SOON))
        self.assertEqual(inside, [{}, {}, {}])
        self.assertEqual(self.server.memory, {"chat": NEVER})
        self.assertEqual(len(self.lines), 2)

    def test_an_answer_in_another_form_loses_no_model(self):
        for odd in (None, "soon", "2026-12-23T10:00:00"):
            with self.subTest(odd):
                self.server.memory.clear()
                self.server.memory["chat"] = NEVER
                self.run_watch([True, True], partial(self.server.memory.update, odd=odd))
                self.assertEqual(self.server.memory["chat"], NEVER)

    def test_a_menu_that_is_back_early_gets_the_memory_back(self):
        self.server.memory.update({"chat": NEVER, "voice": SOON})
        self.assertEqual(self.run_watch([True, False, True], self.idle), [{}, {}])
        self.assertEqual(self.server.memory, {"chat": NEVER, "voice": SOON})

    def test_a_moment_without_an_answer_from_systemd_loses_no_model(self):
        self.server.memory.update({"chat": NEVER, "voice": SOON})
        answers = [True, models.ModelError("systemd gives no answer"), False, False, False]

        def playing():
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        models.watch(self.base, playing, lambda _seconds: None, self.lines.append)
        self.assertEqual(self.server.memory, {"chat": NEVER, "voice": SOON})
        self.assertIn("systemd gives no answer", " ".join(self.lines))

    def test_nothing_loaded_means_nothing_to_bring_back(self):
        self.run_watch([True], self.idle)
        self.assertEqual((self.server.asked, self.lines), ([], []))

    def test_an_ai_that_is_away_does_not_end_the_watch(self):
        self.base = "http://127.0.0.1:1"
        self.assertEqual(len(self.run_watch([True, True], self.idle)), 2)
        self.assertEqual(len(self.lines), 2)

    def test_a_container_docker_does_not_know_is_named(self):
        with self.assertRaises(models.ModelError) as caught:
            models.address("no-such-container-here")
        self.assertIn("no-such-container-here", str(caught.exception))


class UnitTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.programs = Path(folder.name)

    def answer(self, name, stand_in, says):
        shutil.copy(Path(__file__).parent / "stubs" / f"{stand_in}.sh", self.programs / name)
        (self.programs / name).chmod(0o755)
        return unittest.mock.patch.dict("os.environ", {"PATH": str(self.programs), "SAYS": says})

    def test_the_menu_counts_as_on_until_it_has_saved_everything(self):
        states = {"active": True, "activating": True, "deactivating": True, "inactive": False, "failed": False}
        for state, on in states.items():
            with self.subTest(state=state), self.answer("systemctl", "says", state):
                self.assertEqual(models.menu_on("menu.service"), on)

    def test_a_silent_systemd_is_an_error(self):
        with self.answer("systemctl", "fail", ""), self.assertRaises(models.ModelError) as caught:
            models.menu_on("menu.service")
        self.assertIn("menu.service", str(caught.exception))

    def test_a_house_without_local_ai_asks_nobody(self):
        with self.answer("docker", "touch_asked", ""), unittest.mock.patch.dict("os.environ", {"GAMES_OLLAMA_CONTAINER": "none"}):
            self.assertEqual(models.main(), 0)
        self.assertFalse((self.programs / "asked").exists())


if __name__ == "__main__":
    unittest.main()
