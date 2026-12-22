#!/usr/bin/env python3
from __future__ import annotations

import argparse
import contextlib
import datetime
import gzip
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import zlib
from collections.abc import Iterator
from pathlib import Path

PEOPLE = "people"
RECORD = "person.json"
LIST = "withdrawn.csv"
CONSENT = re.compile(r"^\d{8}T\d{6}Z$")
LINE = re.compile(r"^(\d{8}T\d{6}Z),(\d{4}-\d{2}-\d{2})$")
APART = re.compile(r"[_.-]+")
QUOTED = re.compile(r'"([^"\n]+)"')
SQLITE = b"SQLite format 3\x00"
GZIP = b"\x1f\x8b"
HEAD = 8192
PROGRAMS = ("skills", "plugins", "hooks", "installs", "runtime", "SOUL.md")
ENTRY = "\n§\n"
GONE = "[deleted]"
PLAIN = "deleted"
CHATS = ("messages", "responses", "conversations")
WHO = ("user_id", "chat_id", "session_key", "display_name", "origin_json")
CACHES = ("audio_cache", "image_cache", "video_cache", "cache/audio", "cache/images", "cache/vision", "cache/videos")
FRAGILE = re.compile(r".*\.ya?ml|\.env")
SHORT = 3
SEARCH_TABLES = "SELECT name FROM sqlite_master WHERE type = 'table' AND sql LIKE '%USING fts5%'"
SURE_LENGTH = 5
BUSY = 60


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


def write_same_owner(path: Path, text: str) -> None:
    info = path.stat() if path.exists() else path.parent.stat()
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".forget.")
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        out.write(text)
    os.chmod(temporary, info.st_mode & 0o777 if path.exists() else 0o600)
    if os.geteuid() == 0:
        os.chown(temporary, info.st_uid, info.st_gid)
    os.replace(temporary, path)


def save_list(data: Path, entries: dict[str, str]) -> None:
    target = data / PEOPLE / LIST
    old = read_list(good_lines(target.read_text(encoding="utf-8"))) if target.exists() else {}
    lines = [f"{consent},{withdrawn}\n" for consent, withdrawn in sorted({**old, **entries}.items())]
    write_same_owner(target, "".join(lines))


def pattern(words: set[str], others: set[str]) -> re.Pattern | None:
    """Args:
        words: names and contacts of the person.
        others: the words of the other records; "Jens" is no "Jen" with an s when somebody is called that.

    Returns:
        What finds each of them as a whole word, also with the s of "Quillon's" or "Quillons"; None without any word.
    """
    if not words:
        return None
    ending = {word + "s" for word in words if (word + "s").casefold() not in others}
    both = words | ending
    forms = "|".join(map(re.escape, sorted(both | {json.dumps(word)[1:-1] for word in both}, key=len, reverse=True)))
    return re.compile(rf"(?<!\w)(?:{forms})(?:['’]s)?(?!\w)", re.IGNORECASE)


def words_of(record: Path) -> tuple[set[str], set[str]]:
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
    names, contacts = ({word.strip() for word in words if len(word.strip()) > 1} for words in lists)
    return names, contacts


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
    write_same_owner(record, json.dumps(fixed))


def words_of_others(data: Path, consent: str) -> set[str]:
    """Args:
        data: the agent's data folder.
        consent: the time of the person's consent.

    Returns:
        The names and contacts in the other records, whole and word by word, in small letters.
    """
    others: set[str] = set()
    for record in (data / PEOPLE).glob(f"*/{RECORD}"):
        if record.parent.name != consent:
            with contextlib.suppress(Refused):
                for word in set().union(*words_of(record)):
                    others |= {word.casefold(), *word.casefold().split()}
    return others


def names(value: object, words: re.Pattern) -> bool:
    """Args:
        value: a value of a database or a JSON file.
        words: the names and contacts of the person.

    Returns:
        Whether it names the person. Numbers, and words in bytes that are no text, count from five signs on.
    """
    if isinstance(value, bytes):
        try:
            value = value.decode()
        except UnicodeDecodeError:
            return any(len(hit[0]) >= SURE_LENGTH for hit in words.finditer(value.decode(errors="ignore")))
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return False
    text = str(value)
    return (isinstance(value, str) or len(text) >= SURE_LENGTH) and words.search(text) is not None


def without(value: object, words: re.Pattern) -> object:
    """Args:
        value: a value read from JSON.
        words: the names and contacts of the person.

    Returns:
        The value; a sentence that names the person is gone as a whole, an identifier loses only the name.
    """
    if isinstance(value, dict):
        return {words.sub(GONE, key): without(item, words) for key, item in value.items()}
    if isinstance(value, list):
        return [without(item, words) for item in value]
    return stripped(str(value), words) if names(value, words) else value


def emptied(value: object, words: re.Pattern) -> object:
    """Args:
        value: a value of a database that names the person.
        words: the names and contacts of the person.

    Returns:
        What takes its place; a packed value is gone as a whole.
    """
    return b"" if isinstance(value, bytes) else stripped(str(value), words)


def stripped(text: str, words: re.Pattern) -> str:
    """Args:
        text: a text that names the person.
        words: the names and contacts of the person.

    Returns:
        The text without the entries, lines or sentences that name them.
    """
    if text.lstrip()[:1] in ("{", "["):
        try:
            return json.dumps(without(json.loads(text), words), ensure_ascii=False)
        except ValueError:
            pass
    if ENTRY in text:
        text = ENTRY.join(entry for entry in text.split(ENTRY) if not words.search(entry))
    if "\n" in text:
        return "".join(line for line in text.splitlines(keepends=True) if not words.search(line))
    return GONE if len(text.split()) > SHORT else words.sub(GONE, text)


def clean_text(path: Path, words: re.Pattern) -> None:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return
    if not words.search(text):
        return
    if path.parent.name == "memories":
        text = ENTRY.join(entry for entry in text.split(ENTRY) if not words.search(entry))
    else:
        text = words.sub(PLAIN, text) if FRAGILE.fullmatch(path.name) else stripped(text, words)
    write_same_owner(path, text)


def clean_packed(path: Path, words: re.Pattern) -> None:
    # Exception: packed logs and exported chats are second copies, so one that names the person or is broken goes whole.
    try:
        with gzip.open(path, "rt", encoding="utf-8", errors="replace") as lines:
            named = any(words.search(line) for line in lines)
    except (OSError, EOFError, zlib.error):
        named = True
    if named:
        path.unlink()


def clean_file(path: Path, words: re.Pattern) -> None:
    with path.open("rb") as source:
        head = source.read(HEAD)
    if head.startswith(SQLITE):
        clean_database(path, words)
    elif head.startswith(GZIP):
        clean_packed(path, words)
    elif b"\0" not in head:
        clean_text(path, words)


def plain_tables(db: sqlite3.Connection) -> list[str]:
    kinds = db.execute("PRAGMA table_list").fetchall()
    return [name for schema, name, kind, *_ in kinds if schema == "main" and kind == "table" and name[:7] != "sqlite_"]


def columns_of(db: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in db.execute(f"PRAGMA table_info({quoted(table)})")}


def quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def clean_own_chats(db: sqlite3.Connection) -> None:
    """Args:
        db: a database; when it is the chat database, every message of a chat between the person and walle goes.
    """
    known = columns_of(db, "sessions")
    if not {*WHO, "id", "chat_type"} <= known or "session_id" not in columns_of(db, "messages"):
        return
    hit = " OR ".join(f"has_word({column})" for column in WHO)
    db.execute(f"DELETE FROM messages WHERE session_id IN (SELECT id FROM sessions WHERE chat_type = 'dm' AND ({hit}))")


def clean_table(db: sqlite3.Connection, table: str) -> None:
    columns = [quoted(column) for column in sorted(columns_of(db, table))]
    if table in CHATS:
        db.execute(f"DELETE FROM {quoted(table)} WHERE {' OR '.join(f'has_word({column})' for column in columns)}")
        return
    for column in columns:
        change = f"SET {column} = without_word({column}) WHERE has_word({column})"
        try:
            db.execute(f"UPDATE OR REPLACE {quoted(table)} {change}")
        except sqlite3.IntegrityError:
            # Exception: a number that must stay one, such as the key of a row, takes no text.
            db.execute(f"DELETE FROM {quoted(table)} WHERE has_word({column})")


def clean_database(path: Path, words: re.Pattern) -> None:
    db = sqlite3.connect(path, timeout=BUSY, isolation_level=None)
    try:
        db.create_function("has_word", 1, lambda value: names(value, words))
        db.create_function("without_word", 1, lambda value: emptied(value, words))
        db.execute("PRAGMA secure_delete = ON")
        db.execute("BEGIN IMMEDIATE")
        clean_own_chats(db)
        for table in plain_tables(db):
            clean_table(db, table)
        db.execute("COMMIT")
        for (name,) in db.execute(SEARCH_TABLES).fetchall():
            db.execute(f"INSERT INTO {quoted(name)}({quoted(name)}) VALUES ('optimize')")
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        db.close()


def clean_caches(data: Path) -> None:
    for folder in (data / name for name in CACHES):
        if folder.is_dir() and not folder.is_symlink():
            for path in folder.iterdir():
                shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()


def is_record(path: Path, data: Path) -> bool:
    people = data / PEOPLE
    return path == people / LIST or (path.name == RECORD and path.parent.parent == people)


def files_of(data: Path, person: Path) -> Iterator[Path]:
    """Args:
        data: the agent's data folder.
        person: the folder of the person, which goes as a whole.

    Returns:
        Every other file, without links, without the list of deletions and without the records of other people.
    """
    for root, folders, files in os.walk(data, followlinks=False):
        folders[:] = [name for name in folders if Path(root, name) != person]
        for path in (Path(root, name) for name in files):
            if path.is_file() and not path.is_symlink() and not is_record(path, data):
                yield path


def clean_one(path: Path, data: Path, words: re.Pattern) -> None:
    """Args:
        path: a file.
        data: the agent's data folder.
        words: the names and contacts of the person; a file or folder that is named after them goes as a whole.
    """
    for part in [*reversed(path.relative_to(data).parents[:-1]), path.relative_to(data)]:
        if words.search(APART.sub(" ", part.name)) or words.search(part.name):
            shutil.rmtree(data / part) if (data / part).is_dir() else path.unlink()
            return
    clean_file(path, words)


def searches(data: Path, consent: str) -> tuple[re.Pattern | None, re.Pattern | None]:
    """Args:
        data: the agent's data folder.
        consent: the time of consent of a person who has a folder with a record.

    Returns:
        What finds the person in the texts of walle, and what is safe to use in settings and programs too.
    """
    names, contacts = words_of(data / PEOPLE / consent / RECORD)
    others = words_of_others(data, consent)
    own = {word for word in names | contacts if word.casefold() not in others}
    return pattern(own, others), pattern({word for word in own if " " in word or word in contacts}, others)


def forget(data: Path, consent: str) -> None:
    """Args:
        data: the agent's data folder.
        consent: the time of consent of a person who has a folder with a record.

    Raises:
        Refused: when a file could not be searched. The others are done, and the folder stays for the next try.
    """
    folder = data / PEOPLE / consent
    every, sure = searches(data, consent)
    failed = []
    for path in files_of(data, folder):
        words = sure if FRAGILE.fullmatch(path.name) or path.relative_to(data).parts[0] in PROGRAMS else every
        try:
            if words and path.exists():
                clean_one(path, data, words)
        except (OSError, sqlite3.Error, ValueError) as error:
            failed.append(f"{path.relative_to(data)} ({error})")
    if failed:
        raise Refused(f"not yet deleted from {', '.join(failed)}; look there and run this step again")
    clean_caches(data)
    shutil.rmtree(folder)


def add(data: Path) -> Path:
    """Args:
        data: the agent's data folder.

    Returns:
        The new folder of a person who just said yes, named after this moment.
    """
    while True:
        folder = data / PEOPLE / time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        try:
            folder.mkdir(mode=0o700, parents=True)
            return folder
        except FileExistsError:
            time.sleep(1)


def advice(data: Path, consent: str) -> str:
    """Args:
        data: the agent's data folder.
        consent: the time of the person's consent.

    Returns:
        What walle has to look for himself, empty when the script finds everything.
    """
    own = set().union(*words_of(data / PEOPLE / consent / RECORD))
    if not own:
        return f"look yourself: the record of {consent} names nobody, so only the folder is gone"
    others = words_of_others(data, consent)
    shared = sum(word.casefold() in others for word in own)
    if shared:
        return f"look yourself: somebody else has {shared} names or contacts of {consent} too, so those entries stayed"
    return ""


def withdraw(data: Path, consent: str) -> str:
    """Args:
        data: the agent's data folder.
        consent: the time of the person's consent.

    Returns:
        What walle has to look for himself, empty when everything is gone.

    Raises:
        Refused: when nobody consented at that time.
    """
    if not CONSENT.match(consent):
        raise Refused(f"{consent} is no time of consent such as 20260814T193207Z")
    if not (data / PEOPLE / consent).is_dir():
        raise Refused(f"nobody in {data / PEOPLE} consented at {consent}")
    left = advice(data, consent)
    save_list(data, {consent: datetime.date.today().isoformat()})
    forget(data, consent)
    return left


def apply(data: Path, text: str) -> list[str]:
    """Args:
        data: the agent's data folder, as an old copy brought it back.
        text: the deletion list.

    Returns:
        How many people of the list were in the copy and are gone now, and what is left to look for.
    """
    entries = read_list(text)
    (data / PEOPLE).mkdir(mode=0o700, exist_ok=True)
    save_list(data, entries)
    known = read_list((data / PEOPLE / LIST).read_text(encoding="utf-8"))
    here = [consent for consent in known if (data / PEOPLE / consent).is_dir()]
    left = []
    for consent in here:
        repair(data / PEOPLE / consent / RECORD)
        left.append(advice(data, consent))
        forget(data, consent)
    return [f"gone: {len(here)}", *filter(None, left)]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="forget.py")
    parser.add_argument("--data", required=True, type=Path)
    steps = parser.add_subparsers(dest="step", required=True)
    steps.add_parser("add")
    steps.add_parser("withdraw").add_argument("consent")
    steps.add_parser("apply").add_argument("list")
    args = parser.parse_args(argv)
    try:
        if not args.data.is_dir():
            raise Refused(f"{args.data} is no folder")
        if args.step == "add":
            print(add(args.data))
        elif args.step == "withdraw":
            left = withdraw(args.data, args.consent)
            print(f"gone: the person who consented at {args.consent}", *filter(None, [left]), sep="\n")
        else:
            text = sys.stdin.read() if args.list == "-" else Path(args.list).read_text(encoding="utf-8")
            print(*apply(args.data, text), sep="\n")
    except (Refused, OSError, sqlite3.Error) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
