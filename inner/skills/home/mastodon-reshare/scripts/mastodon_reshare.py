import json
import re
import sys
import urllib.request
from pathlib import Path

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
    return {normalise(s["reblog"]["url"]) for s in statuses if s.get("reblog") and s["reblog"].get("url")}


def pending(urls, done):
    known = {normalise(u) for u in done}
    fresh = {normalise(u): u for u in urls if normalise(u) not in known}
    return [fresh[key] for key in sorted(fresh)][:PER_RUN]


def main():
    done = set(json.loads(STATE.read_text())) if STATE.exists() else set()
    done |= boosted()
    todo = pending(mirrored(public_statuses()), done)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(sorted(done | {normalise(u) for u in todo})))
    print(json.dumps({"wakeAgent": bool(todo), "boost": todo}))


if __name__ == "__main__":
    main()
