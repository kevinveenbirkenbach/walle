import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError

import channels
import github_threads
import mail_reader
import outbound
import triage

HOME = Path("/opt/data/private/inbox")
LoginError, ApiError = channels.mastodon_login.LoginError, channels.mastodon_login.api.ApiError


def load(home: Path, now: datetime) -> dict:
    path = home / "queue.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"cursor": github_threads.stamp(now - github_threads.WINDOW), "items": {}, "mails": []}


def household(home: Path) -> list[str]:
    path = home / "household.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def replace(path: Path, text: str) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def ordered(state: dict) -> list[dict]:
    return sorted(state["items"].values(), key=lambda entry: (entry["priority"], entry["created"]))


def page(state: dict) -> str:
    lines = ["# Themen", ""]
    lines += [
        f"- {entry['id']} [{entry['topic']}] Sprache: {entry['language']} {entry['author']} {entry['url']}"
        for entry in ordered(state)
        if entry["topic"]
    ]
    lines += ["", "# Nachrichten", ""]
    for entry in ordered(state):
        lines += [
            f"## {entry['id']} P{entry['priority']} {entry['channel']} {entry['category']} [{entry['status']}]",
            "",
            f"{entry['author']} {entry['url']}",
            "",
            "    " + " ".join(entry["text"].split()) if entry["public"] else "Privat, Text nicht gespeichert.",
            "",
        ]
        if entry["draft"]:
            lines += ["Entwurf, nicht gesendet:", "", *(f"    {line}" for line in entry["draft"].splitlines()), ""]
    lines += ["# Mails, nicht gesendet", ""]
    lines += [f"- {mail['to']} [{mail['status']}] {mail['reason']}" for mail in state["mails"]]
    return "\n".join(lines)


def save(home: Path, state: dict) -> None:
    replace(home / "queue.json", json.dumps(state, ensure_ascii=False, indent=1))
    replace(home / "review.md", page(state))


def take_in(state: dict, found: list[channels.Item], agents: list[str]) -> list[dict]:
    """Args:
        state: the queue.
        found: what a channel holds now, known items too.
        agents: the accounts of the household agents.

    Returns:
        The new entries. Own posts and foreign bots are left out.
    """
    added = []
    for item in found:
        is_foreign_bot = item.bot and item.author not in agents
        if item.key in state["items"] or item.author in triage.RULES["people"]["self"] or is_foreign_bot:
            continue
        entry = triage.sort_in(asdict(item), agents)
        entry["id"] = hashlib.sha256(item.key.encode()).hexdigest()[:10]
        state["items"][item.key] = entry
        added.append(entry)
    return added


def from_github(state: dict, now: datetime) -> list[channels.Item]:
    found, state["cursor"] = github_threads.collect(state["cursor"], now)
    return found


def attempt(name: str, read, failed: list[str]) -> list[channels.Item]:
    try:
        return list(read())
    except (LoginError, ApiError) as error:
        failed.append(f"{name}: {error}")
    except HTTPError as error:
        failed.append(f"{name}: HTTP {error.code}")
    except (OSError, ValueError, KeyError, TypeError) as error:
        failed.append(f"{name}: {type(error).__name__}")
    return []


def report(added: list[dict], drafted: int) -> None:
    if added or drafted:
        counts = Counter(f"{entry['channel']}/{entry['category']}" for entry in added)
        parts = ", ".join(f"{name} {count}" for name, count in sorted(counts.items()))
        print(f"Posteingang: {len(added)} neu, {drafted} Entwürfe, nichts gesendet. {parts}".strip())
    for entry in added:
        if entry["trust"] == "stranger" and entry["category"] == "sensitive":
            print(f"HEIKEL {entry['id']} {entry['channel']}")


def track(home: Path, now: datetime) -> int:
    state, agents, failed, added = load(home, now), household(home), [], []
    own = {"mail": mail_reader.collect, "github": lambda: from_github(state, now)}
    for name, read in (channels.SOURCES | own).items():
        added += take_in(state, attempt(name, read, failed), agents)
    try:
        rules = outbound.load(outbound.RULES)
    except (OSError, ValueError) as error:
        failed.append(f"rules: {type(error).__name__}")
        rules = {}
    drafted = triage.draft_all(list(state["items"].values()), lambda spoken: outbound.notice(rules, spoken), now)
    save(home, state)
    report(added, drafted)
    for line in failed:
        print(f"FEHLER {line}", file=sys.stderr)
    return 1 if failed else 0


def change(home: Path, now: datetime, args: argparse.Namespace) -> int:
    state = load(home, now)
    matching = [entry for entry in state["items"].values() if entry["id"] == args.id]
    if not matching or (args.command == "topic" and not matching[0]["topic"]):
        print("FEHLER: keine solche Nachricht", file=sys.stderr)
        return 1
    changed = matching[0].get(args.command) != args.value
    matching[0][args.command] = args.value
    if args.command == "language" and changed:
        triage.judge_again(matching[0])
    save(home, state)
    return 0


def letter(home: Path, now: datetime, text: str) -> int:
    """Args:
        home: the folder of the queue.
        now: the time of this run.
        text: a JSON object with to, subject, body and confidential.

    Returns:
        0 for a draft, 1 for a held mail. Neither is sent.
    """
    state = load(home, now)
    draft = outbound.mail(json.loads(text), outbound.load(outbound.RULES))
    state["mails"].append(draft)
    save(home, state)
    print(f"{draft['status']}: {draft['reason']}" if draft["reason"] else draft["status"])
    return 1 if draft["status"] == "held" else 0


def show(home: Path, now: datetime) -> int:
    entries = ordered(load(home, now))
    for entry in entries:
        if entry["topic"]:
            print(entry["id"], entry["topic"], entry["channel"], entry["trust"], entry["language"])
    labelled = [entry for entry in entries if entry["label"]]
    right = sum(entry["label"] == entry["category"] for entry in labelled)
    print(f"{len(entries)} Nachrichten, {len(labelled)} beschriftet, Regeln richtig: {right}")
    return 0


def language_code(value: str) -> str:
    """Args:
        value: what was typed after the id.

    Returns:
        The two letters of an ISO 639-1 language code.
    """
    if not re.fullmatch(r"[a-z]{2}", value):
        raise argparse.ArgumentTypeError("give the two-letter code of the language")
    return value


def parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="inbox_track.py")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("show")
    commands.add_parser("mail")
    values = {"topic": {"choices": triage.TOPIC_STATES}, "label": {"choices": triage.CATEGORIES}, "language": {"type": language_code}}
    for name, allowed in values.items():
        command = commands.add_parser(name)
        command.add_argument("id")
        command.add_argument("value", **allowed)
    return parser.parse_args(argv)


def main(argv: list[str], home: Path) -> int:
    args, now = parse(argv), datetime.now(timezone.utc)
    os.umask(0o077)
    home.mkdir(parents=True, exist_ok=True)
    with (home / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.command == "run":
            return track(home, now)
        if args.command == "mail":
            return letter(home, now, sys.stdin.read())
        return show(home, now) if args.command == "show" else change(home, now, args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], HOME))
