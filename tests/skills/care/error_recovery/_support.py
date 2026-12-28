import contextlib
import io
import json
import os
import sqlite3
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import error_recovery
import probe

HERE = Path(__file__).parent
NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc).timestamp()
HOUR = 3600
SCAN = 3 * HOUR
JOB, OTHER = "0123456789ab", "ba9876543210"
QUIET = {"wakeAgent": False}
SCRIPT_ERROR = "Script exited with code 1\nstderr:\nValueError: Zebrastein"
NETWORK_ERROR = "Script exited with code 1\nstderr:\nTimeoutError: Zebrastein"


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def script_text(status, output):
    return f"# Cron Job: A job\n\n**Job ID:** {JOB}\n**Mode:** no_agent (script)\n**Status:** {status}\n\n{output}\n"


def agent_text(prompt, answer):
    return (
        f"# Cron Job: A job\n\n**Job ID:** {JOB}\n**Schedule:** daily\n\n**Prompt Characters:** {len(prompt)}\n"
        f"## Prompt\n\n{prompt}\n\n**Response Characters:** {len(answer)}\n## Response\n\n{answer}\n"
    )


class Bench(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        self.cron, self.state = self.top / "cron", self.top / "state"
        (self.cron / "output").mkdir(parents=True)
        self.jobs = {}
        self.job(JOB)
        with self.ledger() as database:
            database.execute((HERE / "schema.sql").read_text(encoding="utf-8"))
        text = error_recovery.SETTINGS.read_text(encoding="utf-8")
        text = text.replace("/opt/data/cron", str(self.cron)).replace("/opt/data/private/error-recovery", str(self.state))
        self.settings = self.top / "settings.toml"
        self.settings.write_text(text, encoding="utf-8")
        self.web = self.swap(patch.object(probe, "urlopen"))
        self.swap(patch.object(probe.time, "sleep"))

    def swap(self, patched):
        self.addCleanup(patched.stop)
        return patched.start()

    @contextlib.contextmanager
    def ledger(self):
        with contextlib.closing(sqlite3.connect(self.cron / "executions.db")) as database, database:
            yield database

    def job(self, name, **changes):
        self.jobs[name] = {"id": name, "name": "Zebrastein", "state": "scheduled", "last_status": None} | changes
        (self.cron / "jobs.json").write_text(json.dumps({"jobs": list(self.jobs.values())}), encoding="utf-8")

    def run_at(self, end, error, **changes):
        row = {"job": JOB, "status": "failed" if error else "completed", "delivery": "suppressed"} | changes
        times = (iso(end - 5), iso(end - 4), iso(end))
        with self.ledger() as database:
            insert = (HERE / "insert.sql").read_text(encoding="utf-8")
            database.execute(insert, (row["job"], row["status"], row["delivery"], *times, error))

    def archive(self, end, text):
        folder = self.cron / "output" / JOB
        folder.mkdir(exist_ok=True)
        file = folder / f"{int(end)}.md"
        file.write_text(text, encoding="utf-8")
        os.utime(file, (end, end))

    def main(self, now, *arguments):
        output = io.StringIO()
        with patch.object(error_recovery.time, "time", return_value=now), contextlib.redirect_stdout(output):
            self.assertEqual(error_recovery.main(list(arguments), self.settings), 0)
        self.assertNotIn("Zebrastein", output.getvalue())
        return json.loads(output.getvalue())

    def scan(self, now):
        return self.main(now, "scan")

    def only(self, report):
        self.assertTrue(report["wakeAgent"])
        self.assertEqual(len(report["incidents"]), 1)
        return report["incidents"][0]
