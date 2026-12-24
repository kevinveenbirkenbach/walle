import json
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[2] / "inner/skills/care/walle-routine-review/scripts/routine_review.py"
)
SCHEMA = """
CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id, role, content, tool_calls, tool_name, timestamp);
CREATE TABLE sessions (source, model, billing_provider, api_call_count, input_tokens, output_tokens,
 cache_read_tokens, started_at);
"""
SESSION = Path(__file__).with_name("insert_session.sql").read_text()
MESSAGE = (
    "INSERT INTO messages (session_id, role, content, tool_calls, tool_name, timestamp)"
    " VALUES (?, ?, ?, ?, ?, ?)"
)


def call(tool, **arguments):
    return {"function": {"name": tool, "arguments": json.dumps(arguments)}}


class TestRoutineReview(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.now = time.time()
        with closing(self.connect()) as database:
            database.executescript(SCHEMA)

    def connect(self):
        return sqlite3.connect(self.folder / "state.db")

    def ask(self, session, age, *tool_calls):
        with closing(self.connect()) as database, database:
            row = (session, "assistant", None, json.dumps(tool_calls), None, self.now - age)
            database.execute(MESSAGE, row)

    def answer(self, tool, content):
        with closing(self.connect()) as database, database:
            database.execute(MESSAGE, ("a", "tool", content, None, tool, self.now))

    def report(self):
        prices = {"cloud": {"models": {"small": {"cost": {"input": 1, "output": 2}}}}}
        (self.folder / "prices.json").write_text(json.dumps(prices))
        options = {"database": self.folder / "state.db", "prices": self.folder / "prices.json"}
        options |= {"days": 1, "least": 2, "top": 5}
        command = [sys.executable, str(SCRIPT)]
        for name, value in options.items():
            command += [f"--{name}", str(value)]
        return json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)

    def test_a_quiet_day_wakes_nobody(self):
        self.ask("old", 2 * 86400, call("terminal", command="cat /opt/data/config.yaml"))
        self.assertEqual(self.report(), {"wakeAgent": False})

    def test_the_same_target_counts_across_sessions_and_numbers(self):
        self.ask("a", 5, call("terminal", command="curl host/api/v1/videos/17 -d 'private words'"))
        self.ask("b", 5, call("terminal", command="curl host/api/v1/videos/18"))
        self.ask("b", 5, call("terminal", command="cat /opt/data/once.txt"))
        report = self.report()
        self.assertEqual(
            report["targets"], [{"what": "/api/vN/videos/N", "calls": 2, "sessions": 2}]
        )
        self.assertNotIn("private words", json.dumps(report))

    def test_steps_that_follow_each_other_become_a_chain(self):
        for session in ("a", "b"):
            self.ask(session, 5, call("browser_vault", action="fill"), call("browser_exec", code=""))
        expected = [{"what": "browser_vault > browser_exec", "calls": 2, "sessions": 2}]
        self.assertEqual(self.report()["chains"], expected)

    def test_skills_are_counted_and_broken_calls_are_survived(self):
        broken = {"function": {"name": "terminal", "arguments": "{"}}
        for session in ("a", "b"):
            self.ask(session, 5, call("skill_view", name="github"), broken)
        report = self.report()
        self.assertEqual(report["skills"], [{"what": "github", "calls": 2, "sessions": 2}])
        self.assertEqual(report["calls"], 4)

    def test_a_deferred_tool_is_named_by_what_it_ran(self):
        inner = {"name": "browser_vault", "arguments": {"action": "list"}}
        for session in ("a", "b"):
            self.ask(session, 5, call("tool_call", calls=[inner]), call("terminal", command="true"))
        expected = [{"what": "browser_vault > terminal", "calls": 2, "sessions": 2}]
        self.assertEqual(self.report()["chains"], expected)

    def test_only_failed_results_count_as_failures(self):
        self.answer("terminal", '{"output": "KeyError", "exit_code": 0}')
        self.answer("terminal", '{"output": "line\\\\nKeyError: secret", "exit_code": 1}')
        self.answer("skill_view", "This skill explains a KeyError")
        self.ask("a", 5, call("terminal", command="true"))
        self.assertEqual(self.report()["failures"], [["terminal: KeyError", 1]])

    def test_a_model_without_a_known_price_is_not_called_free(self):
        self.ask("a", 5, call("terminal", command="true"))
        with closing(self.connect()) as database, database:
            for model, requests in (("small", 3), ("cloud/small", 2), ("unknown", 1)):
                row = ("cron", model, "cloud", requests, 1_000_000, 500_000, 1_000_000, self.now)
                database.execute(SESSION, row)
        report = self.report()
        self.assertEqual([entry["list_price_usd"] for entry in report["models"]], [3.0, 3.0, None])
        self.assertEqual(report["listed_usd_per_million"], {"cloud: small": [1, 2]})
