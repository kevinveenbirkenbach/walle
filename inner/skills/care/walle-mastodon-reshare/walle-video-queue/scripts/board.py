import fcntl
import json
import os
import re
from contextlib import contextmanager
from datetime import date
from pathlib import Path

HOME = Path("/opt/data/private/podcast/video-queue")
RANKS = ("operator", "new", "upgrade")
KINDS = ("film", "piece")
NAME = "[a-z0-9-]+"
PLACES = ("pi", "station")
GATES = ("render", "upload", "public")
STRAIGHT, CURLY = "'", "\u2019"
STATES = (
    "needs-assets", "ready", "assigned", "running", "rendered", "verified", "uploaded-private", "scheduled", "public", "failed"
)
BLANK = {
    "rank": "new", "kind": "film", "place": "pi", "topical": False, "title": "", "language": "", "recorded": "", "guest": "",
    "channel": "", "consent": "", "replaces": "", "needs": [], "agents": [], "gates": [], "command": [], "folder": "", "output": "",
    "sound": "", "minutes": 30, "source": "", "picture": {}, "description": "", "captions": "", "cover": "", "tags": [],
    "cards": [], "caption": "",
}
KEPT = {
    "state": "needs-assets", "missing": [], "run": "", "attempts": 0, "error": "", "order": "", "submitted": 0, "heard": 0,
    "proof": {}, "uuid": "", "url": "", "date": "", "on_server": False, "preview": "", "gallery": "", "boost": "", "evidence": [],
}
EMPTY = {"jobs": {}, "letters": {}, "lines": [], "told": [], "offers": {}, "files": {}}


class Refused(Exception):
    pass


def replace(path: Path, text: str) -> None:
    fresh = path.with_suffix(".new")
    fresh.touch(mode=0o600)
    fresh.write_text(text, encoding="utf-8")
    fresh.replace(path)


@contextmanager
def opened(home: Path):
    """Args:
        home: the private folder of the queue.

    Yields:
        The board. It is written back in one piece, and not at all when the block fails.
    """
    os.umask(0o077)
    home.mkdir(parents=True, exist_ok=True)
    path = home / "queue.json"
    with (home / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        before = path.read_text(encoding="utf-8") if path.exists() else json.dumps(EMPTY)
        board = json.loads(before)
        yield board
        after = json.dumps(board, ensure_ascii=False, indent=1)
        if after != before:
            replace(path, after)


def find(board: dict, name: str) -> dict:
    if name not in board["jobs"]:
        raise Refused(f"no job {name}")
    return board["jobs"][name]


def tell(board: dict, key: str, text: str) -> None:
    """Args:
        board: the board.
        key: names the event; the same event is told only once.
        text: one line for the operator.
    """
    if key not in board["told"]:
        board["told"].append(key)
        board["lines"].append(text)


def ordered(board: dict, place: str, states: tuple) -> list[str]:
    """Returns:
        The jobs of one place in these states, the operator's episodes first, then new films, then upgrades.
    """
    found = [name for name, job in board["jobs"].items() if job["place"] == place and job["state"] in states]
    return sorted(found, key=lambda name: (RANKS.index(board["jobs"][name]["rank"]), not board["jobs"][name]["topical"]))


def closed(job: dict, gate: str) -> list[str]:
    """Returns:
        The open conditions that stop this step.
    """
    return [entry["text"] for entry in job["gates"] if entry["gate"] == gate and not entry["evidence"]]


def check_facts(facts: dict) -> None:
    unknown = facts.keys() - BLANK.keys()
    if unknown:
        raise Refused(f"unknown fields: {sorted(unknown)}")
    for field, value in facts.items():
        if type(value) is not type(BLANK[field]):
            raise Refused(f"{field} has the wrong type")
    for field, allowed in (("rank", RANKS), ("kind", KINDS), ("place", PLACES)):
        if field in facts and facts[field] not in allowed:
            raise Refused(f"{field} must be one of {allowed}")
    if facts.get("recorded"):
        date.fromisoformat(facts["recorded"])


def add(board: dict, name: str, facts: dict) -> None:
    """Args:
        board: the board.
        name: short name of the new job.
        facts: fields of BLANK; a gate is a dict with gate and text.

    Raises:
        Refused: the name has another character, or the job, its title or its output file is on the board already.
    """
    if not re.fullmatch(NAME, name):
        raise Refused("a job name is made of small letters, digits and hyphens only")
    check_facts(facts)
    others = board["jobs"]
    if name in others:
        raise Refused(f"job {name} exists")
    for field in ("title", "output"):
        if facts.get(field) and any(job[field] == facts[field] for job in others.values()):
            raise Refused(f"another job has the same {field}")
    if not facts.get("output"):
        raise Refused("the output file is not named")
    gates = [close(entry) for entry in facts.get("gates", [])]
    others[name] = json.loads(json.dumps({**BLANK, **KEPT, **facts, "gates": gates}))


def close(entry: dict) -> dict:
    if entry["gate"] not in GATES:
        raise Refused(f"a gate is one of {GATES}")
    return {"gate": entry["gate"], "text": entry["text"], "evidence": ""}


def upload_of(home: Path, name: str) -> Path:
    """Returns:
        The file that remembers the upload of this job.
    """
    return home / "uploads" / f"{name}.json"


@contextmanager
def held(home: Path, name: str, title: str):
    """Args:
        home: the private folder of the queue. Nobody else can change its board inside the block.
        name: the job.
        title: the title an upload begins with inside the block.

    Raises:
        Refused: the job has another title by now.
    """
    with opened(home) as board:
        if find(board, name)["title"] != title:
            raise Refused(f"the title of {name} changed in the meantime, so start the upload again with a new `sheet`")
        yield


def change(board: dict, home: Path, name: str, facts: dict) -> None:
    """Args:
        board: the board.
        home: the private folder of the queue, which remembers each upload that is half done.
        name: the job.
        facts: the fields that get a new value.

    Raises:
        Refused: the change concerns what a started film is made of, or the title of one whose upload has begun.
    """
    check_facts(facts)
    job = find(board, name)
    made_of = {"command", "folder", "output", "sound", "source", "picture", "place", "kind", "gates"}
    if job["state"] not in ("needs-assets", "ready", "failed") and made_of & facts.keys():
        raise Refused(f"{name} is {job['state']}, its making cannot change any more")
    if job["state"] in ("uploaded-private", "scheduled", "public") and "title" in facts:
        raise Refused(f"{name} is uploaded, PeerTube has its title, so it cannot change here")
    if "title" in facts and upload_of(home, name).exists():
        raise Refused(f"the upload of {name} has begun with its title, so finish it before the title changes")
    if "gates" in facts:
        raise Refused("open a gate with evidence instead of replacing it")
    job.update(facts)


def open_gate(board: dict, name: str, text: str, evidence: str) -> None:
    """Args:
        board: the board.
        name: the job.
        text: the condition, word for word; the straight and the curly apostrophe count as the same sign.
        evidence: who agreed where and when.
    """
    if not evidence.strip():
        raise Refused("the evidence is missing")
    wanted = text.replace(CURLY, STRAIGHT)
    same = [entry for entry in find(board, name)["gates"] if entry["text"].replace(CURLY, STRAIGHT) == wanted]
    entries = [entry for entry in same if not entry["evidence"]]
    if not entries:
        raise Refused("no such open condition")
    entries[0]["evidence"] = evidence
