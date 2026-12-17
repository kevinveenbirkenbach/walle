#!/usr/bin/env python3
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

API = "https://api.github.com"
STATE = Path(os.environ.get("PR_WATCH_STATE", "/opt/data/pr-watch/state.json"))
REF = re.compile(r"^(?:https://github\.com/)?([\w.-]+/[\w.-]+?)(?:#|/pull/)(\d+)$")


def api_get(path):
    request = urllib.request.Request(
        API + path,
        headers={
            "Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def checks_state(runs):
    if not runs:
        return "none"
    if any(r["status"] != "completed" for r in runs):
        return "pending"
    if all(r["conclusion"] in ("success", "skipped", "neutral") for r in runs):
        return "success"
    return "failure"


def snapshot(key, get=api_get):
    repo, number = key.split("#")
    pr = get(f"/repos/{repo}/pulls/{number}")
    sha = pr["head"]["sha"]
    runs = get(f"/repos/{repo}/commits/{sha}/check-runs")["check_runs"]
    reviews = get(f"/repos/{repo}/pulls/{number}/reviews")
    return {
        "title": pr["title"],
        "state": "merged" if pr.get("merged") else pr["state"],
        "head": sha,
        "comments": pr["comments"],
        "review_comments": pr["review_comments"],
        "reviews": len(reviews),
        "checks": checks_state(runs),
    }


def diff(old, new):
    keys = ("head", "comments", "review_comments", "reviews", "checks")
    return [f"{k} {old.get(k)}->{new[k]}" for k in keys if old.get(k) != new[k]]


def check(state, get=api_get):
    lines, kept = [], {}
    for key, old in state.items():
        try:
            new = snapshot(key, get)
        except Exception as error:
            lines.append(f"ERROR {key}: {error}")
            kept[key] = old
            continue
        if new["state"] == "merged":
            lines.append(f"MERGED {key} {new['title']} (removed from list)")
        elif new["state"] == "closed":
            lines.append(f"CLOSED {key} {new['title']} (removed from list)")
        else:
            changes = diff(old, new)
            if changes:
                lines.append(f"CHANGED {key} {new['title']}: " + ", ".join(changes))
            kept[key] = new
    return lines, kept


def parse_ref(text):
    match = REF.match(text)
    if not match:
        raise SystemExit(f"bad PR reference: {text} (use owner/repo#N or a PR URL)")
    return f"{match.group(1)}#{match.group(2)}"


def load():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save(state):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2, sort_keys=True))


def main(argv, get=api_get):
    command = argv[1] if len(argv) > 1 else "check"
    state = load()
    if command == "add":
        for text in argv[2:]:
            key = parse_ref(text)
            state[key] = snapshot(key, get)
            print(f"WATCHING {key} {state[key]['title']}")
    elif command == "remove":
        for text in argv[2:]:
            state.pop(parse_ref(text), None)
    elif command == "list":
        for key, entry in sorted(state.items()):
            print(f"{key} {entry['checks']} {entry['title']}")
        return 0
    elif command in ("check", "cron"):
        lines, state = check(state, get)
        if command == "cron":
            print("\n".join(lines))
        else:
            print("\n".join(lines))
            print(f"WATCHED={len(state)}")
            print("ACTION_NEEDED=" + ("yes" if lines else "no"))
    else:
        raise SystemExit("usage: pr_watch.py add|remove|list|check|cron [owner/repo#N ...]")
    save(state)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
