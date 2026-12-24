import json
import re
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def request(path, tag):
    headers = {"User-Agent": "walle-issue-watch"}
    if tag:
        headers["If-None-Match"] = tag
    url = "https://api.github.com/repos/" + path
    try:
        with urlopen(Request(url, headers=headers), timeout=12) as response:
            if response.status != 200:
                raise OSError("Unexpected status")
            return json.load(response), response.headers.get("ETag")
    except HTTPError as error:
        if error.code == 304 and tag:
            return None
        raise


def update(url, state, fetch):
    previous = state.get(url)
    result = fetch(url.removeprefix("https://github.com/"), previous[2] if previous else None)
    if result is None:
        return []
    issue, tag = result
    status, timestamp = issue["state"], issue["updated_at"]
    if status not in ("open", "closed") or not isinstance(timestamp, str) or not timestamp:
        raise ValueError("Invalid issue")
    state[url] = [status, timestamp, tag]
    if not previous or previous[:2] == [status, timestamp]:
        return []
    label = "offen" if status == "open" else "geschlossen"
    return [f"GitHub-Aktualisierung ({label}): {url}"]


def scan(urls, state, fetch):
    lines = []
    for url in dict.fromkeys(urls):
        if not re.fullmatch(r"https://github\.com/[\w-]+/[\w.-]+/issues/[1-9][0-9]*", url, re.ASCII):
            raise ValueError("Expected a GitHub issue URL")
        try:
            lines.extend(update(url, state, fetch))
        except HTTPError as error:
            lines.append(f"GitHub HTTP {error.code}: {url}")
        except (OSError, ValueError, KeyError, TypeError):
            lines.append(f"GitHub-Prüfung fehlgeschlagen: {url}")
    return lines


def main(folder):
    urls = json.loads((folder / "issues.json").read_text(encoding="utf-8"))
    if not isinstance(urls, list) or not urls:
        raise ValueError("Expected a non-empty list of issue URLs")
    path = folder / "seen.json"
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    prior = state.copy()
    lines = scan(urls, state, request)
    if state != prior:
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state), encoding="utf-8")
        temporary.replace(path)
    for line in lines:
        print(line)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
