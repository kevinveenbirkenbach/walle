import hashlib
import re
import tomllib
from datetime import datetime, timedelta
from pathlib import Path

RULES = tomllib.loads(Path(__file__).with_name("rules.toml").read_text(encoding="utf-8"))
REPLIES = tomllib.loads(Path(__file__).with_name("replies.toml").read_text(encoding="utf-8"))
UNCLEAR = "unclear"
CATEGORIES = (*RULES["categories"], UNCLEAR)
TOPIC_STATES = ("new", "proposed", "voting", "interview", "produced")
SIGNATURE = " \u2014 Walle \U0001f916"
INVITED = ("praise", "criticism")
PER_HOUR = 10
PER_DAY = 50
PER_PERSON = 2


def category(text: str) -> str:
    """Returns:
        The first category of rules.toml that fits. Praise together with criticism is unclear.
    """
    found = [
        name
        for name, patterns in RULES["categories"].items()
        if any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)
    ]
    if not found or found == ["criticism", "praise"]:
        return UNCLEAR
    return found[0]


def language(text: str) -> str:
    """Returns:
        The language code, empty when no language or more than one fits best.
    """
    words = set(re.findall(r"\w+", text.lower()))
    counts = {name: len(words & set(known)) for name, known in RULES["languages"].items()}
    best = [name for name, count in counts.items() if count and count == max(counts.values())]
    return best[0] if len(best) == 1 else ""


def trust(author: str, household: list[str]) -> str:
    if author in RULES["people"]["operator"]:
        return "operator"
    return "household" if author in household else "stranger"


def priority(entry: dict) -> int:
    if entry["trust"] != "stranger":
        return 1 if entry["trust"] == "operator" else 2
    if entry["own"] and entry["channel"] == "github":
        return 3
    return 4 if entry["own"] and entry["category"] == "question" else 5


def reply_kind(entry: dict) -> str:
    return "topic" if entry["topic"] else entry["category"]


def status(entry: dict) -> str:
    if entry["trust"] != "stranger":
        return entry["trust"]
    if entry["category"] == "spam":
        return "ignored"
    if entry["channel"] == "mail":
        return "flagged" if entry["category"] == "sensitive" else "answer"
    return public_status(entry) if entry["public"] else "waiting"


def public_status(entry: dict) -> str:
    if entry["category"] == "sensitive":
        return "flagged"
    if entry["topic"] and entry["category"] in {"question", "bug"}:
        return "answer"
    kind = reply_kind(entry)
    return "waiting" if kind in REPLIES["texts"] and entry["language"] in REPLIES["texts"][kind] else "answer"


def sort_in(item: dict, household: list[str]) -> dict:
    """Args:
        item: the fields of a channels.Item.
        household: the accounts of the household agents, as name@host.

    Returns:
        The queue entry with category, priority, topic state and status. The text of a private message is dropped.
    """
    entry = item | {"category": category(item["text"]), "language": language(item["text"]), "label": "", "draft": ""}
    entry["trust"] = trust(item["author"], household)
    is_refused = entry["trust"] == "stranger" and entry["category"] in ("sensitive", "spam")
    entry["topic"] = "new" if item["tagged"] and item["public"] and not is_refused else ""
    entry["audience"] = "thread" if item["public"] else "sender"
    entry["text"] = item["text"] if item["public"] else ""
    entry["priority"] = priority(entry)
    entry["status"] = status(entry)
    return entry


def judge_again(entry: dict) -> None:
    """Args:
        entry: a queue entry whose language was corrected. A draft in the old language is dropped.
    """
    if entry["status"] in ("drafted", "waiting", "held", "answer"):
        entry.pop("drafted", None)
        entry["draft"] = ""
        entry["status"] = status(entry)


def compose(entry: dict) -> str:
    """Returns:
        A ready text from replies.toml. No word of the message goes into it.
    """
    kind, spoken = reply_kind(entry), entry["language"]
    texts = REPLIES["texts"][kind][spoken]
    number = int(hashlib.sha256(entry["key"].encode()).hexdigest(), 16)
    text = texts[number % len(texts)] + SIGNATURE
    return f"{text}\n\n{REPLIES['invitation'][spoken]}" if kind in INVITED else text


def may_draft(entries: list[dict], author: str, now: datetime) -> bool:
    drafted = [(datetime.fromisoformat(each["drafted"]), each["author"]) for each in entries if "drafted" in each]
    day = [name for moment, name in drafted if now - moment < timedelta(days=1)]
    hour = [name for moment, name in drafted if now - moment < timedelta(hours=1)]
    return len(hour) < PER_HOUR and len(day) < PER_DAY and day.count(author) < PER_PERSON


def is_repeat(entries: list[dict], entry: dict) -> bool:
    return not entry["public"] and any(
        "drafted" in each and not each["public"] and each["author"] == entry["author"] for each in entries
    )


def draft_all(entries: list[dict], notice, now: datetime) -> int:
    """Args:
        entries: the whole queue.
        notice: gives the fixed text for a private message in a language, empty when it must be held.
        now: the time of this run.

    Returns:
        How many drafts were written.
    """
    count = 0
    waiting = [entry for entry in entries if entry["status"] in ("waiting", "held")]
    for entry in sorted(waiting, key=lambda each: (each["priority"], each["created"])):
        if is_repeat(entries, entry):
            entry["status"] = "repeat"
            continue
        text = compose(entry) if entry["public"] else notice(entry["language"])
        if not text:
            entry["status"] = "held"
        elif may_draft(entries, entry["author"], now):
            entry.update(draft=text, drafted=now.isoformat(), status="drafted")
            count += 1
    return count
