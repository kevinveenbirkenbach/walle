import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
PULL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
STAMP = re.compile(r"^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ?")
COLOUR = re.compile(r"\x1b\[[\d;]*m")
TELLING = re.compile(
    r"##\[error\]|\w+(?:Error|Exception)\b|^(?:FAIL|ERROR|FAILED)\b"
    r"|\[(?:low|medium|high|critical)\]|finding\(s\)"
)
BAD = ("failure", "timed_out", "startup_failure")
SMALLEST_TAIL = 15


def question(path):
    request = urllib.request.Request(API + path)
    request.add_unredirected_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
    return request


def read(path):
    with urllib.request.urlopen(question(path), timeout=30) as answer:
        return answer.read().decode(errors="replace")


def telling(log, top):
    lines = [COLOUR.sub("", STAMP.sub("", line)).rstrip() for line in log.splitlines()]
    lines = [line for line in lines if line]
    found = list(dict.fromkeys(line for line in lines if TELLING.search(line)))
    return (found or lines[-SMALLEST_TAIL:])[-top:]


def failed(ask, repository, number):
    head = json.loads(ask(f"/repos/{repository}/pulls/{number}"))["head"]["sha"]
    answer = json.loads(ask(f"/repos/{repository}/commits/{head}/check-runs?per_page=100"))
    checks = answer["check_runs"]
    waiting = sum(check["status"] != "completed" for check in checks)
    print(f"{head[:12]}: {len(checks)} checks, {waiting} still running")
    return [check for check in checks if check["conclusion"] in BAD]


def show(ask, repository, check, top):
    print(f"\nRED {check['name']} {check['html_url']}")
    if check["app"]["slug"] != "github-actions":
        print(check["output"]["summary"])
        return
    try:
        log = ask(f"/repos/{repository}/actions/jobs/{check['id']}/logs")
    except urllib.error.HTTPError as error:
        print(f"log not readable: HTTP {error.code}")
        return
    print("\n".join(telling(log, top)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pull")
    parser.add_argument("--top", type=int, required=True)
    args = parser.parse_args()
    address = PULL.match(args.pull)
    if not address:
        sys.exit("give the address of a pull request: https://github.com/owner/name/pull/7")
    for check in failed(read, *address.groups()):
        show(read, address[1], check, args.top)


if __name__ == "__main__":
    main()
