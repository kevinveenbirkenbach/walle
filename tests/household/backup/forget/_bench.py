import importlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest.mock
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[4] / "inner/skills/care/walle-person-forget/scripts"
with unittest.mock.patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
    forget = importlib.import_module("forget")

QUILLON, BRISA = "20260814T193207Z", "20260901T080000Z"
PEOPLE = {
    QUILLON: {"names": ["Quillon Testmann", "Quillon"], "contacts": ["@quillon:example.org", "4910000001"]},
    BRISA: {"names": ["Brisa"], "contacts": ["@brisa:example.org"]},
}
WILL = {"names": ["Will Test", "Will"], "contacts": ["@will:example.org"]}
TABLES = """
CREATE TABLE sessions (id TEXT PRIMARY KEY, chat_type TEXT, user_id TEXT, chat_id INTEGER, session_key TEXT,
    display_name TEXT, origin_json TEXT);
CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, content TEXT);
CREATE VIRTUAL TABLE messages_fts USING fts5(content, content='messages', content_rowid='id');
CREATE TRIGGER put AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts(rowid, content) VALUES (new.id, new.content); END;
CREATE TRIGGER cut AFTER DELETE ON messages BEGIN
    INSERT INTO messages_fts(messages_fts, rowid, content) VALUES ('delete', old.id, old.content); END;
CREATE TABLE routes (key TEXT PRIMARY KEY, note TEXT);
"""
FACTS_TABLE = "CREATE TABLE facts ({})"
ADD_FACT = "INSERT INTO facts VALUES (?)"
FACTS = "SELECT * FROM facts"
ADD_CHAT = "INSERT INTO sessions VALUES (?,?,?,?,?,?,?)"
ADD_MESSAGE = "INSERT INTO messages(session_id, content) VALUES (?,?)"
ADD_ROUTE = "INSERT INTO routes VALUES (?,?)"
MESSAGES = "SELECT content FROM messages ORDER BY id"
STILL_FOUND = "SELECT count(*) FROM messages_fts WHERE messages_fts MATCH 'quillon OR morning'"
CHAT = "SELECT user_id, origin_json FROM sessions WHERE id = ?"
JUNK = b"SQLite format 3\x00" + b"junk" * 300


class ForgetTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        for consent, record in PEOPLE.items():
            self.record(consent, record)
            self.write(f"people/{consent}/voice.txt", "features")

    def write(self, name, content):
        path = self.data / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return path

    def record(self, consent, record):
        return self.write(f"people/{consent}/person.json", json.dumps(record))

    def run_script(self, *args, stdin=""):
        command = [sys.executable, str(SCRIPTS / "forget.py"), "--data", str(self.data), *args]
        return subprocess.run(command, input=stdin, capture_output=True, text=True, check=False)

    def withdraw(self):
        return forget.withdraw(self.data, QUILLON)

    def asked(self):
        path = self.data / "people" / QUILLON / "ask.txt"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def assert_gone(self, said):
        self.assertTrue(said[0].startswith("gone: "), said)
        self.assertFalse((self.data / "people" / QUILLON).exists())

    def assert_open(self, said):
        self.assertTrue(said[0].startswith("ask: "), said)
        self.assertTrue(self.asked())

    def table(self, name, columns, rows):
        db = sqlite3.connect(self.data / name)
        self.addCleanup(db.close)
        db.execute(FACTS_TABLE.format(columns))
        db.executemany(ADD_FACT, [(row,) for row in rows])
        db.commit()
        return lambda: [row[0] for row in db.execute(FACTS)]

    def database(self, sessions, said):
        db = sqlite3.connect(self.data / "state.db")
        self.addCleanup(db.close)
        db.executescript(TABLES)
        db.executemany(ADD_CHAT, sessions)
        db.executemany(ADD_MESSAGE, said)
        db.commit()
        return db

    def messages(self, db):
        return [row[0] for row in db.execute(MESSAGES)]
