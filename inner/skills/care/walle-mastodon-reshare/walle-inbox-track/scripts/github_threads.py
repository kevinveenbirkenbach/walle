import urllib.parse
from datetime import datetime, timedelta

import channels

API = "https://api.github.com"
HOST = "github.com"
ME = "wallededomo"
THREADS_PER_RUN = 4
WINDOW = timedelta(days=7)
INDEX_DELAY = timedelta(minutes=10)


def stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def search(since: str) -> list[dict]:
    query = {"q": f"involves:{ME} updated:>={since}", "sort": "updated", "order": "asc", "per_page": THREADS_PER_RUN}
    return channels.comments.read(f"{API}/search/issues?{urllib.parse.urlencode(query)}")["items"]


def posts(thread: dict, since: str):
    yield thread | {"kind": "issue"}
    for post in channels.comments.read(f"{thread['comments_url']}?since={since}&per_page=100"):
        yield post | {"kind": "comment"}
    if "pull_request" not in thread:
        return
    pull = thread["pull_request"]["url"]
    for post in channels.comments.read(f"{pull}/comments?since={since}&per_page=100"):
        yield post | {"kind": "review"}
    for post in channels.comments.read(f"{pull}/reviews?per_page=100"):
        if "submitted_at" in post:
            yield post | {"kind": "review", "created_at": post["submitted_at"]}


def item(post: dict, own: bool) -> channels.Item:
    text = channels.comments.plain(post["body"])
    return channels.Item(
        key=post["html_url"],
        channel="github",
        kind=post["kind"],
        author=channels.person(post["user"]["login"], HOST),
        bot=post["user"]["type"] == "Bot",
        text=text,
        url=post["html_url"],
        reply_to=str(post["id"]),
        created=post["created_at"],
        public=True,
        own=own,
        tagged=f"#{channels.TAG}".lower() in text.lower(),
    )


def is_for_me(post: dict, own: bool, since: str) -> bool:
    if not post["user"] or not post["body"] or post["created_at"] < since:
        return False
    return own or f"@{ME}" in post["body"].lower()


def collect(cursor: str, now: datetime) -> tuple[list[channels.Item], str]:
    """Args:
        cursor: threads that changed since then are read, the oldest first.
        now: the time of this run.

    Returns:
        The items and the next cursor. Posts are read from a fixed window, because a thread
        moves behind the cursor when it changes again.
    """
    since, found = stamp(now - WINDOW), []
    threads = search(cursor)
    for thread in threads:
        own = bool(thread["user"]) and thread["user"]["login"] == ME
        found += [item(post, own) for post in posts(thread, since) if is_for_me(post, own, since)]
    is_full = len(threads) == THREADS_PER_RUN
    return found, threads[-1]["updated_at"] if is_full else stamp(now - INDEX_DELAY)
