import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import explainer
import hashtag_watch
import ledger as ledgers

NOW = int(datetime(2026, 12, 27, 12, tzinfo=timezone.utc).timestamp())
HOUR = ledgers.HOUR
LIMITS = {
    "per_hour": 1, "max_wait_hours": 24, "reorder_above": 6, "urgent_hours": 6, "short_question": 160, "max_pictures": 12,
    "per_person_day": 2, "per_server": 6, "max_waiting": 60, "apologies_per_day": 10, "calls_per_day": 40,
}
WATCH = {"tag": "AskWalle", "action": "gallery", "needs_mention": True, "every_minutes": 10}
CARD = {"head": "Light bends", "text": "Water drops bend the light of the sun.", "alt": "Card: water drops bend light."}


def question(number, **changes):
    fields = {
        "id": f"{number:012x}", "reply_to": str(number), "author": f"p{number}@a.test", "language": "en",
        "text": "How does a rainbow form?", "tag": "AskWalle", "noticed": NOW, "asked": NOW, "status": "waiting", "kind": "",
        "publish": True, "reason": "", "tries": 0, "closed": 0, "answered": 0, "step": "", "cards": [], "url": "",
    }
    return fields | changes


def status(number, words, **changes):
    fields = {
        "id": str(number), "uri": f"https://a.test/{number}", "created_at": "2026-12-27T11:50:00.000Z",
        "visibility": "public", "reblog": None, "language": "en", "account": {"acct": f"p{number}@a.test", "bot": False},
        "content": f'<p><span><a href="https://microblog.veen.world/@walle" class="u-url mention">@<span>walle</span></a></span> {words} '
                   '<a href="https://a.test/tags/askwalle" class="mention hashtag">#<span>AskWalle</span></a></p>',
        "tags": [{"name": "askwalle"}], "mentions": [{"acct": "walle"}],
    }
    return fields | changes


def verdict(count, **changes):
    return {"allowed": True, "language": "en", "title": "Why rainbows shine", "cards": [CARD] * count} | changes


def draw(folder, name, cards, sign):
    folder.mkdir(parents=True)
    for number, _ in enumerate(cards):
        (folder / f"{number}.jpg").write_bytes(b"jpeg")
    return [{"file": str(folder / f"{number}.jpg"), "alt": card["alt"]} for number, card in enumerate(cards)]


class LedgerCase(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / "home"
        self.words = Path(folder.name) / "words.txt"
        self.words.write_text("Zebrastein\n")
        self.swap(patch.dict(sys.modules, {"painter": SimpleNamespace(draw=draw)}))
        self.read = self.swap(patch.object(ledgers.comments, "read", return_value=[]))
        self.ask = self.swap(patch.object(explainer, "ask", return_value=json.dumps(verdict(3))))

    def swap(self, patched):
        self.addCleanup(patched.stop)
        return patched.start()

    def settings(self, **changes):
        fields = {
            "enabled": True, "publish": False, "model": "m", "private_words": str(self.words), "limits": LIMITS, "watch": [WATCH],
        }
        return fields | changes

    def put(self, *entries):
        with ledgers.opened(self.home) as book:
            book.state["items"] |= {entry["id"]: entry for entry in entries}
            book.save()

    def state(self):
        return json.loads((self.home / "state.json").read_text())

    def entry(self, number):
        return self.state()["items"][f"{number:012x}"]

    def run_step(self, command, now, **changes):
        return hashtag_watch.run(command, self.settings(**changes), self.home, now)
