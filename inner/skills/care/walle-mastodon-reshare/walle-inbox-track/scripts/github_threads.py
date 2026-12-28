import urllib.parse
from datetime import datetime, timedelta

import channels

API = "https://api.github.com"
HOST = "github.com"
ME = "wallededomo"
THREADS_PER_RUN = 4
WINDOW = timedelta(days=7)
INDEX_DELAY = timedelta(minutes=10)
PAGE_SIZE = 100
MOST_RESULTS = 1000
SECOND = timedelta(seconds=1)


def stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def second_after(mark: str) -> str:
    return stamp(datetime.fromisoformat(mark) + SECOND)


def search(since: str, size: int) -> list[dict]:
    query = {"q": f"involves:{ME} updated:>={since}", "sort": "updated", "order": "asc", "per_page": min(size, PAGE_SIZE)}
    found, page = [], 1
    while True:
        items = channels.comments.read(f"{API}/search/issues?{urllib.parse.urlencode(query | {'page': page})}")["items"]
        found += items
        if len(items) < query["per_page"] or len(found) >= size:
            return found[:size]
        page += 1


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


def behind(threads: list[dict], mark: str, done: list[str]) -> str:
    """Args:
        threads: those read last, the oldest first.
        mark: the second the reading began in.
        done: the ids of the threads of that second that were read before.

    Returns:
        The cursor that goes on after these threads.
    """
    last = threads[-1]["updated_at"]
    return " ".join([mark, *done, *(str(thread["id"]) for thread in threads)]) if last == mark else last


def pending(cursor: str) -> tuple[list[dict], str]:
    """Args:
        cursor: threads that changed since then are read, the oldest first. When more threads than
        one run reads changed in that second, the ids of those already read follow the time.

    Returns:
        The threads to read now and the cursor behind them, empty when no thread is left. GitHub shows only
        the first threads of a very full second, so the cursor leaves that second when all of these are read.
    """
    mark, *done = cursor.split()
    size = min(THREADS_PER_RUN + len(done), MOST_RESULTS)
    listed = search(mark, size)
    unread = [thread for thread in listed if thread["updated_at"] != mark or str(thread["id"]) not in done]
    threads = unread[:THREADS_PER_RUN]
    if len(unread) > THREADS_PER_RUN:
        return threads, behind(threads, mark, done)
    if len(listed) < size:
        return threads, ""
    if len(listed) == MOST_RESULTS and listed[-1]["updated_at"] == mark:
        return threads, second_after(mark)
    return threads, behind(threads or listed, mark, done)


def collect(cursor: str, now: datetime) -> tuple[list[channels.Item], str]:
    """Args:
        cursor: what the last run returned.
        now: the time of this run.

    Returns:
        The items and the next cursor. Posts are read from a fixed window, because a thread
        moves behind the cursor when it changes again.
    """
    since, found = stamp(now - WINDOW), []
    threads, following = pending(cursor)
    for thread in threads:
        own = bool(thread["user"]) and thread["user"]["login"] == ME
        found += [item(post, own) for post in posts(thread, since) if is_for_me(post, own, since)]
    return found, following or stamp(now - INDEX_DELAY)
