import hashlib
import html
import re
import urllib.parse
from datetime import datetime

from ledger import channels, triage

HOST = channels.MASTODON.host
PAGE, PAGES = 40, 3
OVERLAP = 1800
SNOWFLAKE = 16
LONGEST = 600
ANCHOR = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.DOTALL)
ACCOUNT = re.compile(r"[a-z0-9_.-]+@[a-z0-9.-]+\.[a-z0-9-]+")


def id_at(moment: int) -> str:
    """Returns:
        The smallest id a post of this moment can have on Mastodon.
    """
    return str((moment * 1000) << SNOWFLAKE)


def start(note: dict | None, now: int, longest: int) -> str:
    """Args:
        note: what the last look at this hashtag left behind, None before the first one.
        now: the time of this run.
        longest: seconds a question may wait; older posts are not looked for.

    Returns:
        The id after which to read. It reaches back a little, because posts of other servers arrive late and get
        an id of the time they were written.
    """
    if note and note["resume"]:
        return note["resume"]
    last = max(note["at"], now - longest) if note else now
    return id_at(last - OVERLAP)


def numbered(page: list) -> list[dict]:
    return [post for post in page if isinstance(post, dict) and re.fullmatch(r"[0-9]{1,20}", str(post.get("id")))]


def read(tag: str, after: str) -> tuple[list[dict], str]:
    """Args:
        tag: the hashtag without its sign.
        after: only newer posts are asked for.

    Returns:
        The posts, and where to go on when there were more than one run reads. No key is used.
    """
    found = []
    for _ in range(PAGES):
        query = urllib.parse.urlencode({"limit": PAGE, "min_id": after})
        page = channels.comments.read(f"https://{HOST}/api/v1/timelines/tag/{urllib.parse.quote(tag)}?{query}")
        valid = numbered(page)
        found += valid
        if len(page) < PAGE or not valid:
            return found, ""
        after = str(max(int(status["id"]) for status in valid))
    return found, after


def is_public_word(status: dict) -> bool:
    return status["visibility"] == "public" and not status["reblog"] and not status["account"]["bot"]


def is_wanted(status: dict, watch: dict) -> bool:
    own = triage.RULES["people"]["self"]
    author = channels.person(status["account"]["acct"], HOST)
    if not is_public_word(status) or author in own or not ACCOUNT.fullmatch(author):
        return False
    if watch["tag"].lower() not in {tag["name"].lower() for tag in status["tags"]}:
        return False
    named = {channels.person(mention["acct"], HOST) for mention in status["mentions"]}
    return not watch["needs_mention"] or not named.isdisjoint(own)


def question(markup: str, tag: str) -> str:
    """Returns:
        The words of the post without accounts and without the hashtag that called you; other hashtags stay as words.
    """

    def word(match: re.Match) -> str:
        text = channels.comments.plain(match[2]).replace(" ", "")
        if "mention" not in match[1] and "hashtag" not in match[1]:
            return match[0]
        is_topic = text.startswith("#") and text[1:].lower() != tag.lower()
        return html.escape(text[1:]) if is_topic else ""

    text = channels.comments.plain(ANCHOR.sub(word, markup))
    text = re.sub(rf"@\S+|#{re.escape(tag)}\b", " ", text, flags=re.IGNORECASE)
    return " ".join(text.split())[:LONGEST]


def language(status: dict, text: str) -> str:
    found = triage.language(text)
    if found or not status["language"]:
        return found
    return status["language"][:2]


def entry(status: dict, watch: dict, now: int) -> dict:
    text = question(status["content"], watch["tag"])
    return {
        "id": key(status), "reply_to": str(status["id"]), "author": channels.person(status["account"]["acct"], HOST),
        "language": language(status, text), "text": text, "tag": watch["tag"], "noticed": now,
        "asked": min(int(datetime.fromisoformat(status["created_at"]).timestamp()), now),
        "status": "waiting", "kind": "", "reason": "", "tries": 0, "closed": 0, "answered": 0,
        "step": "", "cards": [], "url": "",
    }


def key(status: dict) -> str:
    return hashlib.sha256(status["uri"].encode()).hexdigest()[:12]


def collect(book, watch: dict, found: list, now: int) -> list[dict]:
    fresh = []
    for status in sorted(found, key=lambda each: int(each["id"])):
        try:
            identifier = key(status)
            if identifier in book.state["seen"] or not is_wanted(status, watch):
                continue
            fresh.append(entry(status, watch, now))
            book.state["seen"][identifier] = now
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError):
            book.tell("invalid", "⚠️ Fragen-Galerie: Beitrag nicht lesbar.", now)
    return fresh


def look(book, watch: dict, longest: int, now: int) -> list[dict]:
    """Args:
        book: the ledger; it learns how far this hashtag is read and which posts are known.
        watch: one entry of settings.toml.
        longest: seconds a question may wait.
        now: the time of this run.

    Returns:
        One entry for each new post that counts, the oldest first. Nothing when it is not time to look again.
    """
    notes, name = book.state["read"], watch["tag"].lower()
    note = notes[name] if name in notes else None
    if note and now - note["at"] < watch["every_minutes"] * 60 - 30:
        return []
    found, resume = read(watch["tag"], start(note, now, longest))
    notes[name] = {"at": now, "resume": resume}
    return collect(book, watch, found, now)
