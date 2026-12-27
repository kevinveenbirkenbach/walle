import copy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import board as boards
import releases

NOW = 1798286400.0
PROOF = {"sha256": "x", "seconds": 60.0, "size": "1280x720"}


class QueueCase(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.board = copy.deepcopy(boards.EMPTY)

    def job(self, name, **facts):
        state = facts.pop("state", "ready")
        kept = {key: facts.pop(key) for key in list(facts) if key in boards.KEPT}
        boards.add(self.board, name, {"output": str(self.home / f"{name}.mp4"), **facts})
        self.board["jobs"][name].update(kept, state=state)
        return self.board["jobs"][name]

    def paper_job(self, name, **facts):
        for part in ("description", "captions", "cover"):
            (self.home / part).write_text("text", encoding="utf-8")
            facts[part] = str(self.home / part)
        facts = {
            "title": f"{name} | Folge 1", "language": "de", "recorded": "2026-12-26", "guest": "Guest",
            "channel": releases.desk.CHANNEL, "consent": "yes, today", "state": "verified", "proof": PROOF, **facts,
        }
        return self.job(name, **facts)

    def desk(self, titles=(), episodes=None):
        state = {"episodes": episodes or {}, "requests": []}
        place = patch.object(releases.desk, "STATE", self.home / "desk.json")
        place.start()
        self.addCleanup(place.stop)
        for name, value in (("load", state), ("channel_titles", list(titles)), ("save", None)):
            patcher = patch.object(releases.desk, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return state

    def digest(self):
        patcher = patch.object(releases.checks, "digest", return_value=PROOF["sha256"])
        patcher.start()
        self.addCleanup(patcher.stop)
