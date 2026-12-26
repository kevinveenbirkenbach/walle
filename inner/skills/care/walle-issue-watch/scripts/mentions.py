import json
import os
import re
import sys
from pathlib import Path

ROOT = Path("/opt/data/private/github-issues")


def direct(text: str, login: str) -> bool:
    plain = re.sub(r"```.*?```|`[^`]*`|^[ \t]*>[^\n]*$", "", text, flags=re.MULTILINE | re.DOTALL)
    return bool(re.search(rf"(?<![\w@-])@{re.escape(login)}(?![\w-])", plain, re.IGNORECASE))


def classify(text: str) -> list[str]:
    topics = {
        "settings": r"aspm|apst|pcie|link speed|cmdline|settings",
        "status": r"stable|uptime|update|dropout|recurr|crash|fail|error",
        "hardware": r"controller|drive|model|firmware|ssd",
    }
    return [name for name, pattern in topics.items() if re.search(pattern, text, re.IGNORECASE)]


def collect(tracker, config: dict, seen: set[int]) -> list[dict]:
    url = config["issue"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/issues/[0-9]+", url):
        raise ValueError("invalid issue path")
    endpoint = f"{tracker.API}/repos/{url}/comments"
    found = []
    for page in range(1, 21):
        rows = tracker.channels.comments.read(f"{endpoint}?per_page=100&page={page}&since={config['since']}")
        for row in rows:
            if eligible(tracker, row, seen):
                found.append({"id": int(row["id"]), "topics": classify(row["body"])})
        if len(rows) < 100:
            return found
    raise RuntimeError("comment page limit reached")


def eligible(tracker, row: dict, seen: set[int]) -> bool:
    if row["id"] in seen or not row["user"] or row["user"]["type"] != "User":
        return False
    if row["user"]["login"].lower() == tracker.ME or not row["body"]:
        return False
    return tracker.is_for_me(row, False, "") and direct(row["body"], tracker.ME)


def main() -> None:
    sys.path.insert(0, str(ROOT / "tracker"))
    import github_threads

    os.umask(0o077)
    config = json.loads((ROOT / "mention-target.json").read_bytes())
    path = ROOT / "mentions.json"
    seen = set(json.loads(path.read_bytes())) if path.exists() else set()
    found = collect(github_threads, config, seen)
    if found:
        seen.update(entry["id"] for entry in found)
        fresh = path.with_suffix(".new")
        fresh.write_text(json.dumps(sorted(seen)))
        fresh.replace(path)
    print(json.dumps({"mentions": found} if found else {"wakeAgent": False}))


if __name__ == "__main__":
    main()
