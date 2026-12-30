import importlib
import json
import os
import sqlite3
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

CHARTS = "inner.skills.walle-whiteboard-brainstorm.walle-obeya-show.scripts.charts"
build, contacts, forecast, records, timeline, traffic = (
    importlib.import_module(f"{CHARTS}.{name}")
    for name in ("build", "contacts", "forecast", "records", "timeline", "traffic")
)
HERE = Path(__file__).parent
NOW = datetime(2026, 3, 10, 12, 7, tzinfo=timezone.utc).timestamp()
HOUR = 3600
VIEW = (forecast.floor(NOW, 900), 900)
SECRET = "Zebrastein"


def iso(moment):
    return datetime.fromtimestamp(moment, timezone.utc).isoformat()


def job(submitted, last, state):
    return {
        "place": "station", "state": state, "submitted": submitted, "order": f"order-{last}", "date": "",
        "title": SECRET, "picture": {"erstes_bild": 1, "letztes_bild": last},
    }


def said(session, role, ago, kind):
    is_user = role == "user"
    return (session, role, NOW - ago, kind, f"$id{ago}" if is_user else None, None if is_user else "stop", 0)


def words(svg):
    return [node.text for node in ElementTree.fromstring(svg).iter() if node.text and node.text.strip()]


class Bench(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name)
        for name in ("results", "pieces", "receipts", "out", "in"):
            (self.top / name).mkdir()
        self.write("queue.json", {"jobs": {f"film-{SECRET}": job(NOW - HOUR, 3000, "assigned")}})
        for number in range(4):
            self.result(f"order-{number}", NOW - (5 - number) * HOUR)
        self.write("plan.json", {"ranges": [{"kind": "own", "key": "a", "first": 1, "last": 100}]})
        self.write("state.json", {"sound": False})
        self.write("milestones.json", [])
        news = {"id": "news", "name": SECRET, "enabled": True, "next_run_at": iso(NOW + HOUR)}
        self.write("jobs.json", {"jobs": [news]})
        self.write("inbox.json", {"items": {"1": {"channel": "github", "author": SECRET, "created": iso(NOW - HOUR)}}})
        self.write("photos.json", {"done": []})
        self.write("rooms.json", {"sent": [NOW - HOUR]})
        os.utime(self.top / "inbox.json", (NOW, NOW))
        self.letter("out", NOW - HOUR)
        self.letter("in", NOW - 2 * HOUR)
        self.store([said("chat", "user", HOUR, None), said("copy", "user", HOUR, None)])
        self.settings = self.all_settings()

    def write(self, name, data):
        path = self.top / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def result(self, name, ended):
        (self.top / "results" / name).mkdir()
        self.write(f"results/{name}/protokoll.json", {"auftrag": name, "bilder": 500, "fertig_um": iso(ended)})

    def letter(self, way, moment):
        path = self.top / way / f"{SECRET}.md"
        path.write_text(SECRET, encoding="utf-8")
        os.utime(path, (moment, moment))

    def store(self, rows):
        path = self.top / "store.db"
        path.unlink(missing_ok=True)
        with closing(sqlite3.connect(path)) as database:
            database.executescript((HERE / "schema.sql").read_text(encoding="utf-8"))
            database.executemany((HERE / "insert.sql").read_text(encoding="utf-8"), rows)
            database.commit()

    def all_settings(self):
        at = {path.stem: str(path) for path in self.top.iterdir()}
        return {
            "step_minutes": 15, "hours_back": 4, "hours_ahead": 24,
            "groups": [{"heading": "Film", "parts": ["station", "pieces", "steps", "jobs"]}],
            "station": {
                "name": "Station", "queue": at["queue"], "results": at["results"], "done": "Station fertig",
                "other": "Station weitere", "scenes": {}, "smallest": 100, "recent": 12,
            },
            "pieces": {
                "name": "Eigene", "plan": at["plan"], "pieces": at["pieces"], "kind": "own", "done": "Eigene fertig",
                "label": "Eigene", "smallest": 20, "recent": 12,
            },
            "steps": {
                "name": "Schritte", "state": at["state"], "receipts": at["receipts"], "milestones": at["milestones"],
                "labels": {"sound": "Ton"},
            },
            "jobs": {"name": "Termine", "file": at["jobs"], "labels": {"news": "Zeitung"}},
            "contacts": {
                "names": {
                    "operator": "Operator", "machine": "Robots", "groups": "Gruppen", "code": "GitHub", "posts": "Posts",
                },
                "database": at["store"], "operator": "@operator:example.org", "queue": at["queue"],
                "results": at["results"], "mailbox_out": at["out"], "mailbox_in": at["in"], "github": at["inbox"],
                "github_me": "me@example.org", "github_hours": 3, "photos": at["photos"], "rooms": at["rooms"],
                "uncovered": ["Nicht erfasst: Mail"],
            },
        }
