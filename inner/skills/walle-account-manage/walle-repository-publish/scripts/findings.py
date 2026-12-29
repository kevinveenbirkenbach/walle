from datetime import UTC, datetime
from typing import NamedTuple

import servers

HOUR = 60 * 60
DAY = 24 * HOUR
SLACK = HOUR
SHORT = 12
MADE = "the server where it is made"
COPIED = "the server of the copies"


class Finding(NamedTuple):
    colour: str
    name: str
    kind: str
    text: str


def moment(seconds):
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%d %H:%M UTC")


def silent(name, record, now, who):
    """
    Args:
        name: the repository or the account.
        record: what is remembered about it; keeps since when nobody answered.
        now: seconds since 1970.
        who: the server that did not answer.

    Returns:
        The finding, red once the silence is a day old.
    """
    since = record.setdefault("silent", now)
    colour = "red" if now - since >= DAY - SLACK else "unknown"
    return Finding(colour, name, "silent", f"{who} gave no usable answer, first at {moment(since)}")


def behind(original, copy, record, now):
    """
    Args:
        original: commits of the branches and tags where the repository is made.
        copy: the same of the copy.
        record: what is remembered; keeps for each difference what the copy had and since when.
        now: seconds since 1970.

    Returns:
        Since when the copy stands still although the original went on, or None when both are the same.
    """
    known = record.get("behind", {})
    differ = {name: copy.get(name) for name in {*original, *copy} if original.get(name) != copy.get(name)}
    record["behind"] = {
        name: known[name] if name in known and known[name]["copy"] == commit else {"copy": commit, "since": now}
        for name, commit in differ.items()
    }
    return min((each["since"] for each in record["behind"].values()), default=None)


def compared(name, original, copy, record, now):
    since = behind(original.commits, copy.commits, record, now)
    if since is None:
        return Finding("green", name, "same", f"the same {len(copy.commits)} branches and tags on both servers")
    colour = "red" if now - since >= DAY - SLACK else "behind"
    differences = len(record["behind"])
    return Finding(colour, name, "old", f"{differences} branches or tags of the copy are old, first seen {moment(since)}")


def is_lost(address, original, record):
    """
    Args:
        address: where the repository is made.
        original: its branches and tags, None when it is gone.
        record: what is remembered about it; "good" is the last commit of the main branch that was seen there, "branch" the
            name that the main branch had then.

    Returns:
        Whether that commit is no longer in the history of the branch it was on, or of the main branch when that one is gone.

    Raises:
        Silent: the history did not arrive.
    """
    good = record.get("good")
    if good is None or original is None:
        return False
    name = record["branch"] if record["branch"] in original.commits else original.head
    if original.commits.get(name) == good:
        return False
    return name not in original.commits or not servers.still_there(address, name, good)


def trouble(name, original, lost, good):
    """
    Args:
        name: the repository.
        original: its branches and tags, None when it is gone.
        lost: whether the last good commit is gone from the history.
        good: that commit, None at the first look.

    Returns:
        The finding, or None when all is well where the repository is made.
    """
    last = f"; the last good commit is {good[:SHORT]}" if good else ""
    if original is None:
        return Finding("red", name, "gone", f"it is gone where it was made, or it moved away; the copy, if there is one, stays{last}")
    if lost:
        return Finding("red", name, "rewritten", f"a commit is gone from its history{last}")
    return None


def judged(name, addresses, record, now):
    """
    Args:
        name: the repository.
        addresses: where it is made and where its copy lies.
        record: what is remembered about it, brought up to date.
        now: seconds since 1970.

    Returns:
        The finding.
    """
    try:
        original = servers.refs(addresses[0])
        found = trouble(name, original, is_lost(addresses[0], original, record), record.get("good"))
    except servers.Silent:
        return silent(name, record, now, MADE)
    if found:
        return found
    if original.head in original.commits:
        record |= {"good": original.commits[original.head], "branch": original.head}
    try:
        copy = servers.refs(addresses[1])
    except servers.Silent:
        return silent(name, record, now, COPIED)
    record.pop("silent", None)
    if copy is None:
        return Finding("red", name, "missing", "there is no copy that a visitor can see")
    return compared(name, original, copy, record, now)


def leaked(name, address, whole, private, record):
    """
    Args:
        name: the repository.
        address: where it is made.
        whole: whether its history is searched too.
        private: path of every private file by its fingerprint.
        record: what is remembered about the search; "now" in it is the time of this look.

    Returns:
        A finding when private files lie there or nobody could look, else none.
    """
    now = record.pop("now")
    try:
        paths = sorted(private[mark] for mark in servers.files(address, whole) & set(private))
    except servers.Silent:
        return [silent(f"{name} (private files)", record, now, MADE)]
    record.clear()
    text = f"{len(paths)} files of the private settings lie there for everybody, first"
    return [Finding("red", name, "leak", f"{text} {paths[0]}")] if paths else []
