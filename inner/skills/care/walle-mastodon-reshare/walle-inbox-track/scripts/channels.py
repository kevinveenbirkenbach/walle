import importlib
import sys
from dataclasses import dataclass

CARE = "/opt/data/skills/charter/care"
sys.path += [
    f"{CARE}/walle-comment-reply/scripts",
    f"{CARE}/walle-mastodon-login/scripts",
    f"{CARE}/walle-mastodon-reshare/walle-daily-post/scripts",
]

comments = importlib.import_module("comment_replies")
mastodon_login = importlib.import_module("mastodon_login")
pixelfed_api = importlib.import_module("pixelfed_api")

TAG = "StromUndSeele"
PEERTUBE_CHANNELS = ("strom_und_seele", "walle_channel")
VISIBLE = ("public", "unlisted")
GAMES = {"king@castling.club", "king@chess.game.infinito.nexus"}


@dataclass(frozen=True)
class Place:
    channel: str
    host: str


@dataclass(frozen=True)
class Item:
    key: str
    channel: str
    kind: str
    author: str
    bot: bool
    text: str
    url: str
    reply_to: str
    created: str
    public: bool
    own: bool
    tagged: bool


MASTODON = Place("mastodon", "microblog.veen.world")
PIXELFED = Place("pixelfed", "picture.veen.world")


def person(acct: str, host: str) -> str:
    """Args:
        acct: the account as the server names it; only an account of that server has no host in it.
        host: the server that was asked.

    Returns:
        name@host. It never comes from a profile address, because a stranger can choose that.
    """
    name = acct.lstrip("@").lower()
    return name if "@" in name else f"{name}@{host}"


def status_item(place: Place, status: dict, kind: str, own: bool) -> Item:
    account = status["account"]
    return Item(
        key=status["uri"],
        channel=place.channel,
        kind=kind,
        author=person(account["acct"], place.host),
        bot=bool(account["bot"]),
        text=comments.plain(status["content"]),
        url=status["url"] or status["uri"],
        reply_to=str(status["id"]),
        created=status["created_at"],
        public=status["visibility"] in VISIBLE,
        own=own,
        tagged=any(tag["name"].lower() == TAG.lower() for tag in status["tags"]),
    )


def is_game(status: dict) -> bool:
    return bool(GAMES & {status["account"]["acct"], *(mention["acct"] for mention in status["mentions"])})


def unanswered(statuses: list[dict], me: str) -> list[dict]:
    done = {status["in_reply_to_id"] for status in statuses if status["account"]["id"] == me}
    return [status for status in statuses if status["id"] not in done and not is_game(status)]


def mastodon_comments(client, me: str):
    for status in client.get(f"v1/accounts/{me}/statuses", limit=40, exclude_reblogs="true"):
        if status["replies_count"]:
            replies = client.get(f"v1/statuses/{status['id']}/context")["descendants"]
            yield from (status_item(MASTODON, reply, "comment", True) for reply in unanswered(replies, me))


def mastodon_direct(client, me: str):
    for conversation in client.get("v1/conversations", limit=20):
        last = conversation["last_status"]
        if last is None or last["account"]["id"] == me or is_game(last):
            continue
        thread = [*client.get(f"v1/statuses/{last['id']}/context")["ancestors"], last]
        for status in unanswered(thread, me):
            if status["visibility"] == "direct":
                yield status_item(MASTODON, status, "direct", False)


def mastodon_mentions(client, me: str):
    for notice in client.get("v1/notifications", limit=20, **{"types[]": "mention"}):
        status = notice["status"]
        if status is None or status["visibility"] == "direct" or status["account"]["id"] == me:
            continue
        thread = [status, *client.get(f"v1/statuses/{status['id']}/context")["descendants"]]
        if status in unanswered(thread, me):
            yield status_item(MASTODON, status, "mention", status["in_reply_to_account_id"] == me)


def tagged(client, place: Place):
    for status in client.get(f"v1/timelines/tag/{TAG}", limit=40):
        yield status_item(place, status, "hashtag", False)


def mastodon():
    client, me = mastodon_login.connect(), mastodon_login.api.ACCOUNT
    yield from mastodon_comments(client, me)
    yield from mastodon_direct(client, me)
    yield from mastodon_mentions(client, me)
    yield from tagged(client, MASTODON)


def pixelfed():
    client = pixelfed_api.connect()
    me = client.account()["id"]
    for notice in client.get("v1/notifications", limit=40):
        if "status" not in notice or not notice["status"] or notice["status"]["account"]["id"] == me:
            continue
        status = notice["status"]
        kind = "direct" if status["visibility"] == "direct" else "comment"
        yield status_item(PIXELFED, status, kind, str(status["in_reply_to_account_id"]) == me)
    yield from tagged(client, PIXELFED)


def peertube_thread(node: dict):
    for each in comments.walk(node):
        comment = each["comment"]
        if comment["isDeleted"] or any(comments.is_mine(child["comment"]) for child in each["children"]):
            continue
        account = comment["account"]
        yield Item(
            key=comment["url"],
            channel="peertube",
            kind="comment",
            author=person(account["name"], account["host"]),
            bot=False,
            text=comments.plain(comment["text"]),
            url=comment["url"],
            reply_to=str(comment["id"]),
            created=comment["createdAt"],
            public=True,
            own=True,
            tagged=f"#{TAG}".lower() in comment["text"].lower(),
        )


def peertube():
    api = comments.PEERTUBE + "/api/v1"
    for channel in PEERTUBE_CHANNELS:
        for video in comments.read(f"{api}/video-channels/{channel}/videos?count=100")["data"]:
            if not video["comments"]:
                continue
            base = f"{api}/videos/{video['uuid']}/comment-threads"
            for thread in comments.read(f"{base}?count=100")["data"]:
                yield from peertube_thread(comments.read(f"{base}/{thread['id']}"))


SOURCES = {"peertube": peertube, "pixelfed": pixelfed, "mastodon": mastodon}
