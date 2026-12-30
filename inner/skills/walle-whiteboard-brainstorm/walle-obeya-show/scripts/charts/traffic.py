import re
import sqlite3
from contextlib import closing
from pathlib import Path

from .contacts import UNREADABLE, UNTRACKED, Lane, Peer
from .records import BROKEN, load, seconds

PHOTO = re.compile(r"/p/[^/]+/(\d{15,})$")
PHOTO_EPOCH = 1549756800
QUERY = Path(__file__).with_name("messages.sql")


def chats(settings, span):
    """
    Args:
        settings: The session store and the account of the operator.
        span: The first and the last second.

    Returns:
        The moments by kind of chat and role. The store keeps a message again after a compaction, so each moment in a
        room counts once. Text never leaves the store.
    """
    values = {"since": span[0], "until": span[1], "operator": settings["operator"]}
    address = f"{Path(settings['database']).resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(address, uri=True, timeout=5)) as store:
        rows = store.execute(QUERY.read_text(encoding="utf-8"), values).fetchall()
    found = {(kind, role): [] for kind in ("dm", "group") for role in ("user", "assistant")}
    for kind, role, _, moment in rows:
        found[kind, role].append(moment)
    return found


def letters(folder):
    """
    Args:
        folder: One direction of the mailbox.

    Returns:
        When each letter was written. A folder is one letter.
    """
    found = []
    for entry in Path(folder).iterdir():
        files = [entry] if entry.is_file() else [each for each in entry.rglob("*") if each.is_file()]
        if files:
            found.append(min(each.stat().st_mtime for each in files))
    return found


def machine_out(settings, _span):
    jobs = [job for job in load(settings["queue"])["jobs"].values() if job["place"] == "station"]
    return letters(settings["mailbox_out"]) + [job["submitted"] for job in jobs if job["submitted"]]


def machine_in(settings, _span):
    records = sorted(Path(settings["results"]).glob("*/protokoll.json"))
    if not records:
        raise ValueError("no results")
    return letters(settings["mailbox_in"]) + [seconds(load(path)["fertig_um"]) for path in records]


def code(settings, span):
    """
    Args:
        settings: The collected comments, the own account and how old the collection may be.
        span: The first and the last second.

    Returns:
        The moments of the comments by others. The collection leaves the own ones out, so they are not counted here.
    """
    path = Path(settings["github"])
    if span[1] - path.stat().st_mtime > settings["github_hours"] * 3600:
        raise ValueError("the collection is too old")
    items = [item for item in load(path)["items"].values() if item["channel"] == "github"]
    return [seconds(item["created"]) for item in items if item["author"] != settings["github_me"]]


def posts(settings, _span):
    jobs = load(settings["queue"])["jobs"].values()
    films = [seconds(job["date"]) for job in jobs if job["state"] == "public" and job["date"]]
    photos = [PHOTO.search(each) for each in load(settings["photos"])["done"]]
    return films + [(int(each[1]) >> 22) / 1000 + PHOTO_EPOCH for each in photos if each]


def followed(settings, _span):
    return list(load(settings["rooms"])["sent"])


def attempt(read, settings, span):
    try:
        return read(settings, span)
    except (*BROKEN, sqlite3.Error):
        return None


def lane(*parts):
    """
    Args:
        parts: The moments of each source of this lane, None for one that cannot be read.

    Returns:
        The lane. One unreadable source makes it unreadable, because a sum without it would be wrong.
    """
    if any(part is None for part in parts):
        return Lane((), UNREADABLE)
    return Lane(tuple(sorted(moment for part in parts for moment in part)), "")


def peers(settings, span):
    """
    Args:
        settings: Paths, own accounts and the shown name of each counterpart.
        span: The first and the last second.

    Returns:
        The counterparts with both lanes.
    """
    names = settings["names"]
    talk = attempt(chats, settings, span)

    def spoken(kind, role):
        return None if talk is None else talk[kind, role]

    return [
        Peer(names["operator"], "Direktchat", lane(spoken("dm", "user")), lane(spoken("dm", "assistant"))),
        Peer(
            names["machine"], "Briefe, Renderjobs",
            lane(attempt(machine_in, settings, span)), lane(attempt(machine_out, settings, span)),
        ),
        Peer(
            names["groups"], "nur was mich erreicht",
            lane(spoken("group", "user")), lane(spoken("group", "assistant"), attempt(followed, settings, span)),
        ),
        Peer(names["code"], "Kommentare anderer", lane(attempt(code, settings, span)), Lane((), UNTRACKED)),
        Peer(names["posts"], "nur Filme, Galerien", Lane((), UNTRACKED), lane(attempt(posts, settings, span))),
    ]
