import contextlib
import io
import json
import sqlite3
import tomllib
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import unquote

import model_strategy
import remote

HERE = Path(__file__).parent
NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc).timestamp()
DAY = 86400
ROOM, OPERATOR, WALLE = "!room:example.org", "@operator:example.org", "@walle:example.org"
SMALL, LARGE = "anthropic/claude-small", "gpt-large"
QUIET = {"wakeAgent": False}
KEYS = {
    "OLLAMA_BASE_URL": "https://models.example.org/v1", "OLLAMA_API_KEY": "invented",
    "MATRIX_HOMESERVER": "https://matrix.example.org", "MATRIX_ACCESS_TOKEN": "invented", "MATRIX_USER_ID": WALLE,
}
PRICES = {
    "anthropic": {"models": {"claude-small": {"cost": {"input": 1, "output": 5, "cache_read": 0.1, "cache_write": 2}}}},
    "openai": {"models": {"gpt-large": {"cost": {
        "input": 10, "output": 50, "tiers": [{"input": 20, "output": 100, "tier": {"type": "context", "size": 200000}}],
    }}}},
}


class Bench(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.home, self.log = self.top / "private", self.top / "agent.log"
        self.home.mkdir()
        self.log.touch()
        (self.home / "chat.toml").write_text(f'room = "{ROOM}"\noperator = "{OPERATOR}"\n', encoding="utf-8")
        (self.top / "prices.json").write_text(json.dumps(PRICES), encoding="utf-8")
        with self.store() as database:
            database.executescript((HERE / "schema.sql").read_text(encoding="utf-8"))
        text = model_strategy.SETTINGS.read_text(encoding="utf-8")
        places = {
            "/opt/data/logs": self.top, "/opt/data/state.db": self.top / "state.db",
            "/opt/data/models_dev_cache.json": self.top / "prices.json", "/opt/data/private/model-strategy": self.home,
        }
        for place, mine in places.items():
            text = text.replace(f'"{place}"', f'"{mine}"')
        self.settings = self.top / "settings.toml"
        self.settings.write_text(text, encoding="utf-8")
        self.mood = tomllib.loads(text)["mood"]
        self.events, self.older, self.asked = [], {}, []
        self.reader, self.label = "claude-haiku-5-5", lambda text: "neutral"
        for patched in (patch.dict(remote.os.environ, KEYS), patch.object(remote, "urlopen", side_effect=self.web)):
            patched.start()
            self.addCleanup(patched.stop)

    @contextlib.contextmanager
    def store(self):
        with contextlib.closing(sqlite3.connect(self.top / "state.db")) as database, database:
            yield database

    def web(self, question, **_):
        place = unquote(question.full_url)
        if "/chat/completions" in place:
            answer = self.read_messages(json.loads(question.data))
        elif "/messages?" in place:
            answer = {"chunk": self.events}
        else:
            answer = {"sender": self.older[place.rpartition("/event/")[2]]}
        return io.BytesIO(json.dumps(answer).encode())

    def read_messages(self, body):
        texts = [json.loads(line.partition(". ")[2]) for line in body["messages"][1]["content"].splitlines()]
        self.asked.append(texts)
        lines = [f"{at}: {self.label(text)}" for at, text in enumerate(texts, 1)]
        return {"model": self.reader, "choices": [{"message": {"content": "\n".join(lines)}}]}

    def write(self, age, text):
        stamp = datetime.fromtimestamp(NOW - age, timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        with self.log.open("a", encoding="utf-8") as log:
            log.write(f"{stamp},{len(self.log.read_bytes()) % 1000:03} INFO {text}\n")

    def call(self, age, session, model, tokens):
        self.write(age, f"[{session}] agent.conversation_loop: API call #1: model={model} provider=p {tokens} id=x")

    def store_message(self, session, text, age, kind):
        with self.store() as database:
            insert = (HERE / "insert.sql").read_text(encoding="utf-8")
            database.execute(insert, (session, text, NOW - age, kind))

    def say(self, age, text):
        self.store_message("chat", text, age, None)

    def react(self, about, emoji, sender):
        content = {"m.relates_to": {"rel_type": "m.annotation", "event_id": about, "key": emoji}}
        self.event("m.reaction", sender, content)

    def event(self, kind, sender, content):
        name = f"$event{len(self.events)}"
        stamp = (NOW - 60) * 1000
        self.events.append(
            {"type": kind, "sender": sender, "content": content, "event_id": name, "origin_server_ts": stamp}
        )
        return name

    def main(self, word, now):
        output = io.StringIO()
        with patch.object(model_strategy.time, "time", return_value=now), contextlib.redirect_stdout(output):
            self.assertEqual(model_strategy.main([word], self.settings), 0)
        return json.loads(output.getvalue())

    def day(self):
        return self.main("show", NOW)
