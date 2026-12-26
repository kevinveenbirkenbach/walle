import importlib
import json
import re
import sqlite3
import sys
import urllib.request
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.append("/opt/data/skills/charter/care/walle-mastodon-login/scripts")
sys.path.append("/opt/data/skills/charter/care/walle-mastodon-reshare/walle-daily-post/scripts")

ZONE = ZoneInfo("Europe/Berlin")
OPERATOR = "@kevinveenbirkenbach@microblog.veen.world"
PEERTUBE = "https://video.veen.world/api/v1"
CHANNELS = ("strom_und_seele", "walle_channel")
GITHUB = "https://api.github.com/users/wallededomo/events/public?per_page=100"
DATABASE = "file:/opt/data/state.db?mode=ro"
TITLE = "Tagesbericht"
LIMIT = 500
ROOMS = "/opt/data/private/report-rooms.json"
UNTRACKED = "Nicht erfasst: Mail, Mastodon-Benachrichtigungen und fremde DMs, Pixelfed-Kommentare."


def period(day: str) -> tuple[float, float]:
    start = datetime.combine(datetime.fromisoformat(day).date(), time(), ZONE)
    return start.timestamp(), (start + timedelta(days=1)).timestamp()


def inside(stamp: str, span: tuple[float, float]) -> bool:
    return span[0] <= datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp() < span[1]


def fetch(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": "walle"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read(3_000_000))


def names(found) -> str:
    return ", ".join(sorted(set(found))) if found else "niemand"


def incoming_replies(client, recent: list, me: str, span) -> list[str]:
    found = []
    for status in recent:
        if status["replies_count"] and not status["reblog"]:
            context = client.get(f"v1/statuses/{status['id']}/context")["descendants"]
            found += [r["account"]["acct"] for r in context if r["account"]["id"] != me and inside(r["created_at"], span)]
    return found


def classify(mine: list) -> tuple[list, list, list]:
    posts = [s for s in mine if not s["reblog"] and not s["in_reply_to_id"]]
    replies = [s for s in mine if s["in_reply_to_id"]]
    boosts = [s for s in mine if s["reblog"]]
    return posts, replies, boosts


def report_parts(recent: list) -> set:
    """Args:
        recent: Statuses of walle, newest first.

    Returns:
        The ids of the reports among them, with the later parts that answer an earlier part.
    """
    parts = set()
    for status in reversed(recent):
        if TITLE in status["content"] or status["in_reply_to_id"] in parts:
            parts.add(status["id"])
    return parts


def mastodon(span) -> tuple[list[str], list[str]]:
    client = importlib.import_module("mastodon_login").connect()
    me = client.get("v1/accounts/lookup", acct="walle")["id"]
    recent = client.get(f"v1/accounts/{me}/statuses", limit=40)
    reports = report_parts(recent)
    mine = [s for s in recent if inside(s["created_at"], span) and s["id"] not in reports]
    posts, replies, boosts = classify(mine)
    told = [mention["acct"] for s in replies for mention in s["mentions"]]
    incoming = incoming_replies(client, recent, me, span)
    summary = [f"Mastodon: {len(posts)} Beiträge, {len(replies)} Antworten, {len(boosts)} geteilt",
               f"Antworten an mich: {len(incoming)}"]
    return [
        f"Mastodon: {len(posts)} Beiträge, {len(replies)} Antworten an {names(told)}, {len(boosts)} geteilt",
        f"Antworten an mich: {len(incoming)} von {names(incoming)}",
    ], summary


def pixelfed(span) -> list[str]:
    recent = importlib.import_module("pixelfed_api").connect().recent()
    return [f"Pixelfed: {sum(inside(s['created_at'], span) for s in recent)} Beiträge"]


def commenters(video: str, span) -> list[str]:
    threads = fetch(f"{PEERTUBE}/videos/{video}/comment-threads?count=50")["data"]
    written = [c for c in threads if not c["isDeleted"] and inside(c["createdAt"], span)]
    return [f"{c['account']['name']}@{c['account']['host']}" for c in written]


def peertube(span) -> tuple[list[str], list[str]]:
    films, comments = [], []
    for channel in CHANNELS:
        for video in fetch(f"{PEERTUBE}/video-channels/{channel}/videos?count=100")["data"]:
            if inside(video["publishedAt"], span):
                films.append(video["name"])
            comments += commenters(video["uuid"], span)
    lines = [f"PeerTube: {len(films)} neue Videos, {len(comments)} Kommentare von {names(comments)}"]
    return lines + [f"  • {name}" for name in films], [f"PeerTube: {len(films)} neue Videos, {len(comments)} Kommentare"]


def github(span) -> list[str]:
    found = {}
    for event in fetch(GITHUB):
        if not inside(event["created_at"], span):
            continue
        payload = event["payload"]
        items = [payload[key] for key in ("pull_request", "issue") if key in payload]
        label = event["repo"]["name"].split("/")[-1] + "".join(f"#{item['number']}" for item in items[:1])
        kind = event["type"].removesuffix("Event")
        found.setdefault(kind, set()).add(label)
    parts = [f"{kind}: {', '.join(sorted(labels))}" for kind, labels in sorted(found.items())]
    return ["GitHub (öffentlich):"] + [f"  • {part}" for part in (parts if parts else ["nichts"])]


def rooms() -> dict:
    """Returns:
        The names of the chat rooms from the private file ROOMS, none without that file.
    """
    try:
        with open(ROOMS, encoding="utf-8") as file:
            return json.load(file)
    except OSError:
        return {}


def chats(span) -> tuple[list[str], list[str]]:
    known = rooms()
    query = Path(__file__).with_name("chats.sql").read_text(encoding="utf-8")
    with sqlite3.connect(DATABASE, uri=True) as database:
        rows = database.execute(query, span).fetchall()
    lines = [f"  • {'API' if source == 'api_server' else known[name] if name in known else 'Matrix'}: {count} Antworten" for source, name, count in rows]
    private = ["Gespräche:"] + (lines if lines else ["  • keine"])
    return private, [f"Gespräche: {len(rows)}"]


SOURCES = (chats, mastodon, pixelfed, peertube, github)


def report(day: str) -> tuple[str, str]:
    span = period(day)
    lines = [f"📋 {TITLE} {day}"]
    public = lines.copy()
    for source in SOURCES:
        try:
            result = source(span)
        except Exception as error:
            result = [f"{source.__name__}: nicht erreichbar ({type(error).__name__})"]
        private, summary = result if isinstance(result, tuple) else (result, result)
        lines.extend(private)
        public.extend(summary)
    return "\n".join(lines + [UNTRACKED]), "\n".join(public + [UNTRACKED])


def direct_posts(text: str) -> list[str]:
    """Returns:
        The report as posts for the operator only. Other handles lose their @, or Mastodon would send it to them too.
    """
    body = re.sub(r"@(?=\w)", "(at)", text)
    head, parts = OPERATOR + " ", [""]
    for line in body.split("\n"):
        line = line[: LIMIT - len(head) - 1]
        if len(head) + len(parts[-1]) + len(line) + 1 > LIMIT:
            parts.append("")
        parts[-1] += line + "\n"
    return [head + part.rstrip() for part in parts]


def send(day: str, text: str) -> None:
    client = importlib.import_module("mastodon_login").connect()
    previous = None
    for number, part in enumerate(direct_posts(text)):
        body = {"status": part, "visibility": "direct", "language": "de", "in_reply_to_id": previous}
        previous = client.post("v1/statuses", f"walle-report-{day}-{number}", body)["id"]


def main(arguments: list[str]) -> int:
    days = [a for a in arguments if a != "--dry-run"]
    day = days[0] if days else (datetime.now(ZONE).date() - timedelta(days=1)).isoformat()
    text, summary = report(day)
    print(text)
    if "--dry-run" not in arguments:
        send(day, summary)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
