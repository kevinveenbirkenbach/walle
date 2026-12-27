import fcntl
import importlib
import json
import os
import shutil
import sys
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

RESHARE = Path(__file__).resolve().parents[2]
sys.path += [
    str(RESHARE / "walle-inbox-track/scripts"),
    str(RESHARE / "walle-video-queue/scripts"),
    str(RESHARE.parents[1] / "home/walle-name-protect/scripts"),
]

boards = importlib.import_module("board")
channels = importlib.import_module("channels")
triage = importlib.import_module("triage")
comments = channels.comments

HOME = Path("/opt/data/private/hashtag-answer")
HOUR, DAY = 3600, 86400
KEEP = 3 * DAY
OPEN = ("waiting", "ready", "sending")
WITH_DRAFT = ("ready", "sending", "held", "shown")


class Busy(Exception):
    pass


class Ledger:
    def __init__(self, home: Path) -> None:
        self.home = home
        self.path = home / "state.json"
        self.lines = []
        if self.path.exists():
            self.state = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self.state = {"read": {}, "seen": {}, "items": {}, "days": {}, "told": {}}

    def entries(self, *states: str) -> list[dict]:
        return [entry for entry in self.state["items"].values() if entry["status"] in states]

    def folder(self, entry: dict) -> Path:
        return self.home / "drafts" / entry["id"]

    def save(self) -> None:
        boards.replace(self.path, json.dumps(self.state, ensure_ascii=False, indent=1))

    def today(self, now: int) -> Counter:
        day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
        days = self.state["days"]
        if day not in days or not isinstance(days[day], Counter):
            days[day] = Counter(days[day]) if day in days else Counter()
        return days[day]

    def tell(self, key: str, text: str, now: int) -> None:
        """Args:
            key: names the event; the operator hears of the same event once within 24 hours.
            text: one line without a word of a stranger.
            now: the time of this run.
        """
        told = self.state["told"]
        if key not in told or now - told[key] >= DAY:
            told[key] = now
            self.lines.append(text)

    def drop_folders(self) -> None:
        kept = {entry["id"] for entry in self.entries(*WITH_DRAFT)}
        for folder in (self.home / "drafts").glob("*"):
            if folder.name not in kept:
                shutil.rmtree(folder)

    def tidy(self, now: int) -> None:
        state = self.state
        for name in ("seen", "told"):
            state[name] = {key: moment for key, moment in state[name].items() if now - moment < KEEP}
        state["days"] = dict(sorted(state["days"].items())[-7:])
        state["items"] = {
            key: entry for key, entry in state["items"].items() if entry["status"] in OPEN or now - entry["noticed"] < KEEP
        }
        self.drop_folders()


@contextmanager
def opened(home: Path):
    """Args:
        home: the private folder.

    Yields:
        The ledger. Only one program holds it at a time.

    Raises:
        Busy: another run holds it.
    """
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.umask(0o077)
    with (home / "lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Busy from None
        yield Ledger(home)
