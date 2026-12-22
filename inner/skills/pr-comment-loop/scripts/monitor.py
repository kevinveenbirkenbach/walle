#!/usr/bin/env python3
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def github_get(url: str, token: str) -> Any:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except (OSError, urllib.error.URLError) as error:
            last_error = error
            if attempt < 3:
                time.sleep(2**attempt)
    assert last_error is not None
    raise last_error


def external_count(items: list[dict[str, Any]], owner: str) -> int:
    return sum(item.get("user", {}).get("login") != owner for item in items)


def checks_state(runs: list[dict[str, Any]]) -> str:
    if not runs:
        return "none"
    conclusions = [run.get("conclusion") for run in runs]
    failed = {"action_required", "cancelled", "failure", "stale", "startup_failure", "timed_out"}
    if any(conclusion in failed for conclusion in conclusions):
        return "failure"
    if any(run.get("status") != "completed" for run in runs):
        return "pending"
    return "success" if all(conclusion in {"success", "skipped", "neutral"} for conclusion in conclusions) else "failure"


def snapshot(repo: str, number: int, token: str, owner: str) -> dict[str, Any]:
    base = f"https://api.github.com/repos/{repo}"
    pull = github_get(f"{base}/pulls/{number}", token)
    runs = github_get(f"{base}/commits/{pull['head']['sha']}/check-runs?per_page=100", token).get("check_runs", [])
    return {
        "checks": checks_state(runs),
        "comments": pull["comments"],
        "head": pull["head"]["sha"],
        "review_comments": pull["review_comments"],
        "reviews": 0,
        "state": pull["state"],
    }


def run_inner_with_container_secret() -> int:
    command = [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "LogLevel=ERROR",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        f"UserKnownHostsFile={os.environ.get("PR_MONITOR_KNOWN_HOSTS", "/opt/data/pr-comment-loop/known_hosts")}",
        "-i",
        "/run/secrets/hermes-terminal-key",
        f"{os.environ.get("PR_MONITOR_SSH_USER", "hermes")}@{os.environ.get("PR_MONITOR_SSH_HOST", "host.docker.internal")}",
        "docker",
        "exec",
        "-e",
        "PR_MONITOR_INNER=1",
        "hermes",
        "python3",
        "/opt/data/scripts/pr-comment-loop-monitor.py",
    ]
    completed = subprocess.run(command, check=False, text=True, capture_output=True)
    if completed.stderr:
        print(completed.stderr, end="", file=__import__("sys").stderr)
    print(completed.stdout, end="")
    return completed.returncode


def main() -> int:
    if not os.environ.get("PR_MONITOR_INNER"):
        return run_inner_with_container_secret()
    token = os.environ.get("GITHUB_TOKEN")
    tracked = json.loads(Path("/opt/data/pr-watch/state.json").read_text())
    result = {}
    owner = os.environ["PR_WATCH_OWNER"]
    for key in sorted(tracked):
        repo, number = key.rsplit("#", 1)
        result[key] = snapshot(repo, int(number), token, owner)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
