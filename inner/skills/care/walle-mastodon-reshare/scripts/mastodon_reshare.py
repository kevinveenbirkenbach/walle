import importlib
import json
import re
import sys
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.append("/opt/data/skills/charter/care/walle-mastodon-login/scripts")

mastodon_login = importlib.import_module("mastodon_login")

ApiError = mastodon_login.api.ApiError
MASTODON = "https://microblog.veen.world"
HOSTS = ("video.veen.world", "picture.veen.world")
MIRRORS = ("walle@video.veen.world", "walle_channel@video.veen.world", "walle@picture.veen.world")
ACCOUNT = "walle"
STATE = Path("/opt/data/private/mastodon-reshare.json")
ADDRESS = re.compile(r"https://(?:video\.veen\.world/w/[A-Za-z0-9]+|picture\.veen\.world/+p/walle/\d+)")
PER_RUN = 10


def read(url):
    request = urllib.request.Request(url, headers={"User-Agent": "walle", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode()


def normalise(url):
    return re.sub(r"(?<!:)//+", "/", url)


def mirrored(statuses):
    found = []
    for status in statuses:
        if status.get("reblog") or status["account"]["acct"] not in MIRRORS:
            continue
        if status["visibility"] == "public" and ADDRESS.fullmatch(status.get("url") or ""):
            found.append(status["url"])
    return found


def public_statuses():
    api = MASTODON + "/api/v1"
    for acct in MIRRORS:
        try:
            account = json.loads(read(f"{api}/accounts/lookup?acct={acct}"))
            yield from json.loads(read(f"{api}/accounts/{account['id']}/statuses?limit=40&exclude_reblogs=true"))
        except (OSError, ValueError, KeyError) as error:
            print(f"{acct}: {type(error).__name__}", file=sys.stderr)


def boosted():
    api = MASTODON + "/api/v1"
    me = json.loads(read(f"{api}/accounts/lookup?acct={ACCOUNT}"))["id"]
    statuses = json.loads(read(f"{api}/accounts/{me}/statuses?limit=40"))
    return {normalise(s["reblog"]["url"]) for s in statuses if s["visibility"] == "public" and s.get("reblog") and s["reblog"].get("url")}


def pending(urls, done):
    known = {normalise(u) for u in done}
    fresh = {normalise(u): u for u in urls if normalise(u) not in known}
    return [fresh[key] for key in sorted(fresh)][:PER_RUN]


def boost(client, url):
    """Args:
        client: the checked Mastodon client.
        url: the address of one of our own media.

    Raises:
        ApiError: the post is not found, not ours, not public, or the server refuses.
    """
    found = client.get("v2/search", q=url, type="statuses", resolve="true")["statuses"]
    for status in found:
        if status["account"]["acct"] in MIRRORS and status["visibility"] == "public" and normalise(status["url"]) == normalise(url):
            client.post(f"v1/statuses/{status['id']}/reblog", f"walle-boost-{status['id']}", {"visibility": "public"})
            return
    raise ApiError(f"{url} is not found as our own public post")


def boost_all(todo):
    failed = 0
    client = mastodon_login.connect()
    for url in todo:
        try:
            boost(client, url)
        except ApiError as error:
            failed = 1
            print(error, file=sys.stderr)
    return failed


def main():
    state = json.loads(STATE.read_text()) if STATE.exists() else []
    if isinstance(state, list):
        state = {"done": [], "attempts": {}}
    done = set(state["done"]) | {normalise(url) for url in boosted()}
    attempts = Counter(state["attempts"])
    for key in done:
        attempts.pop(key, None)
    exhausted = {url for url, n in attempts.items() if n >= 3}
    todo = pending(mirrored(public_statuses()), done | exhausted)
    for url in todo:
        key = normalise(url)
        attempts[key] += 1
    STATE.parent.mkdir(parents=True, exist_ok=True)
    temp = STATE.with_suffix(".tmp")
    temp.write_text(json.dumps({"done": sorted(done), "attempts": attempts}))
    temp.replace(STATE)
    return boost_all(todo) if todo else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ApiError, mastodon_login.LoginError) as error:
        sys.exit(f"failed: {error}")
