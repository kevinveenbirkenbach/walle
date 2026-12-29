import argparse
import fcntl
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from pathlib import Path

API = "https://api.github.com"
SITE = "https://github.com/"
PAGE_SIZE = 100
RETRY_PAUSES = (5, 20)
LIMITED = {403, 429}
GONE = 404
MERGED = "MERGED "
READ = "read.json"
GOOD_CONCLUSIONS = {"success", "skipped", "neutral"}
UNSEEN = {"updated": "", "head": "", "checks": "PENDING", "seen": [], "unread": {}}


def fetch(request):
    with urllib.request.urlopen(request, timeout=30) as answer:
        return json.load(answer)


def api_get(path):
    request = urllib.request.Request(
        API + path,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "walle-pr-watch"},
    )
    for pause in RETRY_PAUSES:
        try:
            return fetch(request)
        except urllib.error.HTTPError:
            raise
        except OSError:
            time.sleep(pause)
    return fetch(request)


def every_row(get, path, rows_in):
    rows, page = [], 1
    while True:
        batch = rows_in(get(f"{path}?per_page={PAGE_SIZE}&page={page}"))
        rows += batch
        if len(batch) < PAGE_SIZE:
            return rows
        page += 1


def open_pulls(get, author):
    query = urllib.parse.quote(f"is:pr is:open author:{author}")
    found = get(f"/search/issues?q={query}&per_page={PAGE_SIZE}")["items"]
    return {pull["html_url"]: pull for pull in found}


def api_paths(url):
    owner, repository, _, number = url.removeprefix(SITE).split("/")
    base = f"/repos/{owner}/{repository}"
    return base, f"{base}/pulls/{number}", f"{base}/issues/{number}"


def login_of(row):
    return row["user"]["login"] if row["user"] else "a deleted account"


def comments_by_others(get, url, author):
    _, pull, issue = api_paths(url)
    rows = every_row(get, f"{issue}/comments", list) + every_row(get, f"{pull}/comments", list)
    rows += [review for review in every_row(get, f"{pull}/reviews", list) if review["body"]]
    return {row["html_url"]: login_of(row) for row in rows if login_of(row) != author}


def checks_of(get, url, head):
    base, _, _ = api_paths(url)
    runs = every_row(get, f"{base}/commits/{head}/check-runs", lambda answer: answer["check_runs"])
    finished = [run["conclusion"] for run in runs if run["status"] == "completed"]
    if any(conclusion not in GOOD_CONCLUSIONS for conclusion in finished):
        return "RED"
    return "GREEN" if runs and len(finished) == len(runs) else "PENDING"


def result_of(url, old, new):
    is_news = any(old[key] != new[key] for key in ("head", "checks"))
    return [f"{new['checks']} {url}"] if is_news and new["checks"] in ("RED", "GREEN") else []


def visit(get, url, found, old, accounts):
    author, known = accounts
    updated = found["updated_at"]
    head, fresh, unread = old["head"], {}, old["unread"]
    if updated != old["updated"]:
        head = get(api_paths(url)[1])["head"]["sha"]
        written = comments_by_others(get, url, author)
        new = {address: login for address, login in written.items() if address not in old["seen"]}
        unread = {address: login for address, login in new.items() if login in known}
        fresh = {address: login for address, login in new.items() if login not in known}
    entry = {"updated": updated, "head": head, "checks": checks_of(get, url, head)}
    entry |= {"seen": old["seen"] + list(fresh), "unread": unread}
    lines = [f"COMMENT {address} by {login}" for address, login in unread.items()]
    strangers = len(fresh)
    if strangers:
        lines.append(f"OTHERS {url} {strangers}")
    return lines + result_of(url, old, entry), entry


def without_read(state, read):
    """Args:
        state: what the last run kept, also of a version that did not know unread comments yet.
        read: addresses of comments that were read since then.

    Returns:
        The state in which these comments count as seen.
    """
    known = {url: UNSEEN | entry for url, entry in state.items()}
    return {
        url: entry
        | {
            "seen": entry["seen"] + [address for address in read if address.partition("#")[0] == url],
            "unread": {address: login for address, login in entry["unread"].items() if address not in read},
        }
        for url, entry in known.items()
    }


def look(get, url, found, state, accounts):
    try:
        if url in found:
            return visit(get, url, found[url], state[url] if url in state else UNSEEN, accounts)
        pull = get(api_paths(url)[1])
    except urllib.error.HTTPError as error:
        if error.code != GONE:
            raise
        return [f"GONE {url}"], None
    if pull["state"] == "open":
        return [], state[url]
    return [f"{'MERGED' if pull['merged'] else 'CLOSED'} {url}"], None


def check(get, state, accounts):
    lines, kept, waiting = [], dict(state), sorted(state)
    try:
        found = open_pulls(get, accounts[0])
        waiting = sorted(found.keys() | state.keys())
        while waiting:
            news, entry = look(get, waiting[0], found, state, accounts)
            lines += news
            kept[waiting.pop(0)] = entry
    except urllib.error.HTTPError as error:
        if error.code not in LIMITED:
            raise
        lines.append(f"LIMIT {len(waiting)}")
    return lines, {url: entry for url, entry in kept.items() if entry}


def save(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_suffix(".new")
    draft.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(draft, path)


@contextmanager
def spooled(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        waiting = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        yield waiting
        save(path, waiting)


def note_read(state, address):
    """Args:
        state: the file of the watch; the note lies beside it, because a running watch writes its file at its end.
        address: a comment nobody has to be reminded of any more.
    """
    with spooled(state.with_name(READ)) as waiting:
        waiting.append(address)


def set_aside(path, lines):
    merged = [line.removeprefix(MERGED) for line in lines if line.startswith(MERGED)]
    if merged:
        with spooled(path) as waiting:
            waiting.extend(url for url in merged if url not in waiting)
    return [line for line in lines if not line.startswith(MERGED)]


def main(argv, get):
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--author", required=True)
    parser.add_argument("--known", action="append", required=True)
    parser.add_argument("--merged", type=Path)
    args = parser.parse_args(argv)
    state = json.loads(args.state.read_text(encoding="utf-8")) if args.state.exists() else {}
    with spooled(args.state.with_name(READ)) as waiting:
        read = list(waiting)
    state = without_read(state, read)
    lines, state = check(get, state, (args.author, args.known))
    if args.merged:
        lines = set_aside(args.merged, lines)
    if lines:
        print("\n".join(lines))
    save(args.state, state)
    with spooled(args.state.with_name(READ)) as waiting:
        waiting[:] = [address for address in waiting if address not in read]


if __name__ == "__main__":
    main(None, api_get)
