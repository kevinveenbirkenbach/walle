import contextlib
import io
import json
import subprocess
import tomllib
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import box
import compaction_tune

DAY = 86400
NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc).timestamp()
CHAT = "invented"
PLACES = ("/opt/data/logs", "/opt/data/private/compaction-tune", "/proc")


class Bench(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.log = self.top / "logs" / "agent.log"
        self.state = self.top / "private" / "compaction-tune"
        self.log.parent.mkdir()
        self.log.touch()
        (self.top / "proc" / "1").mkdir(parents=True)
        self.now, self.value, self.is_deaf = NOW, 300000, False
        self.start_container()
        text = compaction_tune.SETTINGS.read_text(encoding="utf-8")
        for place, mine in zip(PLACES, (self.log.parent, self.state, self.top / "proc"), strict=True):
            text = text.replace(f'"{place}"', f'"{mine}"')
        self.settings = self.top / "settings.toml"
        self.settings.write_text(text, encoding="utf-8")
        self.triggers = tomllib.loads(text)["triggers"]
        hermes = patch.object(box.subprocess, "run", side_effect=self.hermes)
        self.addCleanup(hermes.stop)
        hermes.start()

    def hermes(self, words, **_):
        if words[2] == "set" and not self.is_deaf:
            self.value = int(words[4])
        said = "null" if self.value is None else self.value
        return subprocess.CompletedProcess(words, 0, f"{said}\n", "")

    def start_container(self):
        self.now += 60
        (self.top / "proc" / "stat").write_text(f"cpu 1 2\nbtime {int(self.now)}\n", encoding="utf-8")
        first = " ".join(["1 (a (b) c) S", *["0"] * 30])
        (self.top / "proc" / "1" / "stat").write_text(first, encoding="utf-8")
        self.now += 60

    def write(self, text):
        self.now += 60
        stamp = datetime.fromtimestamp(self.now, timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        with self.log.open("a", encoding="utf-8") as log:
            log.write(f"{stamp},250 INFO {text}\n")

    def call(self, tokens, seconds):
        self.write(
            f"[{CHAT}] agent.conversation_loop: API call #1: model=m provider=p in={tokens} out=1 total=1"
            f" latency={seconds}s cache=1/2 (50%)"
        )

    def compact(self, trigger, limit):
        record = {
            "commit_status": "committed", "session_id": CHAT, "effective_threshold": limit, "trigger_source": trigger,
        }
        self.write(f"agent.conversation_compression: context compression attempt telemetry: {json.dumps(record)}")

    def rounds(self, count, floor, runway):
        """Args:
            count: how often the chat fills up again after the first compaction.
            floor: size of each prompt between the compactions.
            runway: calls between two compactions.
        """
        self.compact("post_tool", self.value)
        for _ in range(count):
            for _ in range(runway):
                self.call(floor, 2.0)
            self.compact("post_tool", self.value)

    def main(self, word):
        self.now += 60
        output = io.StringIO()
        with patch.object(compaction_tune.time, "time", return_value=self.now), contextlib.redirect_stdout(output):
            self.assertEqual(compaction_tune.main([word], self.settings), 0)
        self.assertNotIn(CHAT, output.getvalue())
        return output.getvalue()

    def why(self):
        self.main("run")
        return self.last_row()["why"]

    def last_row(self):
        return json.loads((self.state / "history.jsonl").read_text(encoding="utf-8").splitlines()[-1])
