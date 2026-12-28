import contextlib
import io
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlsplit

import choice_offer
import matrix_room
import minute_gate

SERVER = "https://matrix.example.org"
ROOM = "!room:example.org"
ME, ANN, BOB = "@walle:example.org", "@ann:example.org", "@bob:example.org"
ONE, TWO, WORDS = "1\ufe0f\u20e3", "2\ufe0f\u20e3", "\U0001f4ac"
BODY = f"Which tea?\n\n{ONE} Mint (recommended)\n{TWO} Black\n{WORDS} Or answer in your own words"
NOW = 1_800_000_000
LATER = 1000
ROUTE = ["approved-route", "box"]
PAGE = 2


class Server:
    def __init__(self):
        self.events, self.writes, self.reads, self.busy = {}, {}, [], 0
        self.is_down = self.is_deaf = self.is_endless = False

    def add(self, sender, kind, content):
        event = f"$event{len(self.events)}"
        self.events[event] = {"event_id": event, "room_id": ROOM, "sender": sender, "type": kind, "content": content}
        return event

    def ask(self, body):
        return self.add(ME, "m.room.message", {"msgtype": "m.text", "body": body})

    def react(self, sender, question, emoji):
        return self.add(sender, "m.reaction", {"m.relates_to": {"rel_type": "m.annotation", "event_id": question, "key": emoji}})

    def edit(self, sender, question):
        relation = {"rel_type": "m.replace", "event_id": question}
        return self.add(sender, "m.room.message", {"body": "* new", "m.relates_to": relation})

    def redact(self, event):
        self.events[event] |= {"content": {}, "unsigned": {"redacted_because": {}}}

    def emojis_of(self, sender):
        return [
            event["content"]["m.relates_to"]["key"] for event in self.events.values()
            if event["sender"] == sender and event["type"] == "m.reaction" and event["content"]
        ]

    def request(self, url, body, _headers, method):
        address = urlsplit(url)
        parts = [unquote(part) for part in address.path.split("/")[4:]]
        if self.is_down:
            return 502, None
        if method == "PUT":
            return self.write(parts[-1], body["m.relates_to"])
        self.reads.append(parts)
        return self.read(parts, parse_qs(address.query))

    def write(self, number, relation):
        if self.busy:
            self.busy -= 1
            return 429, {"retry_after_ms": 10}
        if number not in self.writes:
            self.writes[number] = relation
            if not self.is_deaf:
                self.react(ME, relation["event_id"], relation["key"])
        return 200, {"event_id": "$sent"}

    def read(self, parts, query):
        if parts == ["account", "whoami"]:
            return 200, {"user_id": ME}
        if "m.room.member" in parts:
            return 200, {"membership": "join" if parts[-1] in (ME, ANN, BOB) else "leave"}
        if "relations" in parts:
            return 200, self.page(parts, query)
        return (200, self.events[parts[-1]]) if parts[-1] in self.events else (404, None)

    def page(self, parts, query):
        question, kind = parts[3], parts[4]
        found = [
            event for event in self.events.values()
            if (event["content"].get("m.relates_to") or {}).get("event_id") == question
            and event["content"]["m.relates_to"]["rel_type"] == kind
        ]
        start = int(query["from"][0]) if "from" in query else 0
        has_more = self.is_endless or start + PAGE < len(found)
        return {"chunk": found[start:start + PAGE]} | ({"next_batch": str(start + PAGE)} if has_more else {})


class ChoiceCase(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / "home"
        self.server, self.now, self.commands = Server(), NOW, []
        self.is_cut = self.is_refused = False
        self.addCleanup(os.umask, os.umask(0o077))
        self.swap(patch.object(matrix_room.sso_core, "request", self.server.request))
        self.pause = self.swap(patch.object(matrix_room.time, "sleep"))
        self.swap(patch.object(choice_offer.time, "time", side_effect=lambda: self.now))
        self.swap(patch.object(choice_offer.signal, "alarm"))
        self.swap(patch.object(minute_gate.subprocess, "run", self.use_route))
        self.swap(patch.dict(os.environ, {"MATRIX_HOMESERVER": SERVER, matrix_room.KEY_NAME: "invented"}))

    def swap(self, patched):
        self.addCleanup(patched.stop)
        return patched.start()

    def offer(self, question):
        return choice_offer.attach(self.home, ROOM, question, ANN)

    def asked(self):
        question = self.server.ask(BODY)
        self.offer(question)
        return question

    def use_route(self, command, **_options):
        self.commands.append(command)
        if self.is_refused:
            return SimpleNamespace(returncode=255)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = choice_offer.main(["watch"], self.home)
        if self.is_cut:
            raise subprocess.TimeoutExpired("route", 1)
        return SimpleNamespace(returncode=code)

    def watch(self):
        self.now += LATER
        return minute_gate.gate(self.home, ROUTE)

    def told(self):
        report = self.watch()
        return [(each["status"], each["emojis"]) for each in report["answers"]] if "answers" in report else []
