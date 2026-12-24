from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
from pathlib import Path

PEOPLE = "people"
RECORD = "person.json"
ASK = "ask.txt"
MARKS = "ask.json"
LIST = "withdrawn.csv"
CONSENT = re.compile(r"^\d{8}T\d{6}Z$")
LINE = re.compile(r"^(\d{8}T\d{6}Z),(\d{4}-\d{2}-\d{2})$")
QUOTED = re.compile(r'"([^"\n]+)"')


class Refused(Exception):
    pass


def good_lines(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if LINE.match(line))


def read_list(text: str) -> dict[str, str]:
    """Args:
        text: the deletion list, one line per person.

    Returns:
        The date of withdrawal per time of consent.

    Raises:
        Refused: when a line holds anything but the two dates.
    """
    found = {}
    for number, line in enumerate(text.splitlines(), 1):
        match = LINE.match(line)
        if not match:
            raise Refused(f"line {number} of the deletion list is not <consent>,<withdrawal>")
        found[match[1]] = match[2]
    return found


def listed(data: Path) -> dict[str, str]:
    """Args:
        data: the agent's data folder.

    Returns:
        The good lines of the deletion list in it.
    """
    path = data / PEOPLE / LIST
    return read_list(good_lines(path.read_text(encoding="utf-8", errors="replace"))) if path.exists() else {}


def write_same_owner(path: Path, content: bytes) -> None:
    info = path.stat() if path.exists() else path.parent.stat()
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".forget.")
    with os.fdopen(handle, "wb") as out:
        out.write(content)
    os.chmod(temporary, info.st_mode & 0o777 if path.exists() else 0o600)
    if os.geteuid() == 0:
        os.chown(temporary, info.st_uid, info.st_gid)
    os.replace(temporary, path)


def save_list(data: Path, entries: dict[str, str]) -> None:
    """Args:
        data: the agent's data folder.
        entries: the lines to add to its list. A line that is there already keeps the day of the first withdrawal.
    """
    lines = [f"{consent},{gone}\n" for consent, gone in sorted({**entries, **listed(data)}.items())]
    write_same_owner(data / PEOPLE / LIST, "".join(lines).encode())


def words_of(record: Path) -> set[str]:
    """Args:
        record: the person.json of one person.

    Returns:
        The names and the contacts in it.

    Raises:
        Refused: when it is missing or written in another way than the skill says.
    """
    try:
        values = json.loads(record.read_text(encoding="utf-8"))
        lists = [values["names"], values["contacts"]]
        if not all(isinstance(words, list) and all(isinstance(word, str) for word in words) for words in lists):
            raise TypeError
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise Refused(f'{record} must hold {{"names": [...], "contacts": [...]}} with texts in quotes') from error
    return {word.strip() for words in lists for word in words if len(word.strip()) > 1}


def repair(record: Path) -> None:
    """Args:
        record: the person.json of one person in an old copy. A wrong one keeps the texts of both lists, and one that
            cannot be read gets every quoted word in it as a name.
    """
    with contextlib.suppress(Refused):
        words_of(record)
        return
    text = record.read_text(encoding="utf-8", errors="replace") if record.is_file() else ""
    try:
        values = json.loads(text)
        lists = {key: values.get(key, []) for key in ("names", "contacts")}
        lists = {key: words if isinstance(words, list) else [words] for key, words in lists.items()}
        fixed = {key: [str(word) for word in words if isinstance(word, (str, int))] for key, words in lists.items()}
    except (ValueError, AttributeError):
        fixed = {"names": sorted(set(QUOTED.findall(text)) - {"names", "contacts"}), "contacts": []}
    write_same_owner(record, json.dumps(fixed).encode())


def words_of_others(data: Path, consent: str) -> set[str]:
    """Args:
        data: the agent's data folder.
        consent: the time of the person's consent.

    Returns:
        The names and contacts of everybody else who has a folder and stays, whole and word by word, in small letters.
    """
    others: set[str] = set()
    leaving = {consent, *listed(data)}
    for record in (data / PEOPLE).glob(f"*/{RECORD}"):
        if record.parent.name not in leaving:
            with contextlib.suppress(Refused):
                for word in words_of(record):
                    others |= {word.casefold(), *word.casefold().split()}
    return others
