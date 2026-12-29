import json
import os
import signal
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

HOME = Path(os.environ["STAND_IN"])
STORE = HOME / "gh.json"
SITE = "https://github.com/"


def head_of(slug, branch):
    command = ["git", "-C", str(HOME / "github" / slug), "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"]
    return subprocess.run(command, capture_output=True, text=True, check=False).stdout.strip()


def keep(pull):
    """
    Args:
        pull: A pull request, whose commits GitHub keeps at the original.
    """
    at, fork = HOME / "github" / pull["at"], HOME / "github" / pull["fork"]
    command = ["git", "-C", str(at), "fetch", "--quiet", "--force", str(fork), f"{pull['sha']}:refs/pull/{pull['number']}/head"]
    subprocess.run(command, check=True, capture_output=True)


def fail(text):
    print(text, file=sys.stderr)
    sys.exit(1)


def shown(pull):
    sha = head_of(pull["fork"], pull["branch"]) if pull["state"] == "open" else ""
    pull["sha"] = sha or pull["sha"]
    return {**pull, "head": {"sha": pull["sha"]}}


def real_name(store, slug):
    return next((name for name in store["repos"] if name.lower() == slug.lower()), slug)


def repository(store, slug):
    if slug not in store["repos"]:
        fail("gh: Not Found (HTTP 404)")
    found = store["repos"][slug]
    facts = {"owner": {"login": slug.split("/")[0]}, "fork": bool(found["parent"]), "default_branch": found["main"]}
    if found["parent"]:
        facts["parent"] = {"full_name": found["parent"], "default_branch": store["repos"][found["parent"]]["main"]}
    return facts


def issues(store, slug, asked):
    account = asked["creator"][0].lower()
    mine = [pull for pull in store["pulls"] if pull["at"] == slug and pull["fork"].split("/")[0].lower() == account]
    return [{**pull, "pull_request": {"merged_at": pull["merged_at"]}} for pull in mine] + [{"number": 0, "state": "closed"}]


def pulls(store, slug, asked):
    owner, branch = asked["head"][0].split(":", 1)
    return [
        shown(pull)
        for pull in store["pulls"]
        if pull["at"] == slug and pull["fork"].split("/")[0] == owner and pull["branch"] == branch
    ]


def is_open(store, slug, branch):
    return any(pull["state"] == "open" and (pull["at"], pull["branch"]) == (slug, branch) for pull in store["pulls"])


def create(store, slug, fields):
    owner, _, branch = fields["head"].rpartition(":")
    fork = next(each for each, facts in store["repos"].items() if facts["parent"] == slug) if owner else slug
    if fields["title"] == store["refuse"] or is_open(store, slug, branch):
        fail("gh: Validation Failed (HTTP 422)")
    number = len(store["pulls"]) + 1
    store["pulls"].append(
        {
            "at": slug,
            "fork": fork,
            "branch": branch,
            "sha": head_of(fork, branch),
            "number": number,
            "title": fields["title"],
            "body": fields["body"],
            "base": fields["base"],
            "html_url": f"{SITE}{slug}/pull/{number}",
            "state": "open",
            "merged": False,
            "merged_at": None,
            "merge_commit_sha": None,
            "created_at": store["clock"],
        }
    )
    keep(store["pulls"][-1])
    store["clock"] = (datetime.fromisoformat(store["clock"]) + timedelta(minutes=store["minutes"])).isoformat()
    return shown(store["pulls"][-1])


def checked(store, commit, asked):
    first, size = (int(asked["page"][0]) - 1) * int(asked["per_page"][0]), int(asked["per_page"][0])
    rows = store["checks"].get(commit, [])
    kinds = {kind: [row for row in rows if row["kind"] == kind] for kind in ("workflow_runs", "check_runs", "statuses")}
    return {kind: found[first : first + size] for kind, found in kinds.items()}


def release(store, slug):
    return {"tag_name": store["releases"][slug]} if slug in store["releases"] else fail("gh: Not Found (HTTP 404)")


def pull_or_pulls(store, slug, words, asked):
    if not words:
        return pulls(store, slug, asked)
    return next(shown(pull) for pull in store["pulls"] if pull["number"] == int(words[0]))


def read(store, path):
    parts = urlsplit(path)
    words = unquote(parts.path).split("/")
    slug, rest = real_name(store, "/".join(words[1:3])), words[3:]
    asked = parse_qs(parts.query)
    answers = {
        (): lambda: repository(store, slug),
        ("actions",): lambda: checked(store, asked["head_sha"][0], asked),
        ("commits",): lambda: checked(store, rest[1], asked),
        ("issues",): lambda: issues(store, slug, asked),
        ("releases",): lambda: release(store, slug),
        ("pulls",): lambda: pull_or_pulls(store, slug, rest[1:], asked),
    }
    return answers[tuple(rest[:1])]()


def write(store, method, path, fields):
    words = path.split("/")
    if (method, words[3:]) == ("POST", ["pulls"]):
        return create(store, real_name(store, "/".join(words[1:3])), fields)
    if (method, words[3:4], sorted(fields)) != ("PATCH", ["pulls"], ["body", "title"]):
        fail(f"gh: this program may not call {method} {path} (HTTP 403)")
    pull = next(pull for pull in store["pulls"] if pull["number"] == int(words[4]))
    pull.update(fields)
    return shown(pull)


def meanwhile(asked):
    """
    Args:
        asked: What gh is asked now. Something else can happen at home or at GitHub right before the answer.
    """
    at, script = HOME / "meanwhile.at", HOME / "meanwhile.sh"
    if script.exists() and at.read_text(encoding="utf-8") in asked:
        script.rename(HOME / "meanwhile.done")
        subprocess.run(["sh", str(HOME / "meanwhile.done")], check=True, capture_output=True)


def main(argv):
    meanwhile(" ".join(argv))
    store = json.loads(STORE.read_text(encoding="utf-8"))
    store["calls"].append(argv)
    trouble = store["trouble"]
    now = trouble and len(store["calls"]) == trouble["at"]
    if now and trouble["text"]:
        STORE.write_text(json.dumps({**store, "trouble": None}), encoding="utf-8")
        fail(trouble["text"])
    if argv[1] == "--include":
        print(f"HTTP/2.0 200 OK\r\nDate: {datetime.fromisoformat(store['clock']).astimezone(UTC):%a, %d %b %Y %H:%M:%S GMT}\r\n\r")
        answer = {}
    elif argv[1] == "--method":
        answer = write(store, argv[2], argv[3], json.load(sys.stdin))
    else:
        answer = read(store, argv[1])
    STORE.write_text(json.dumps({**store, "trouble": None if now else trouble}), encoding="utf-8")
    if now:
        os.kill(os.getppid(), signal.SIGKILL)
    print(json.dumps(answer))


if __name__ == "__main__":
    main(sys.argv[1:])
