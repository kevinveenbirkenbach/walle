from __future__ import annotations

import contextlib
import gzip
import hashlib
import os
import re
import shutil
import sqlite3
import zlib
from collections.abc import Iterator
from pathlib import Path

from record import ASK, LIST, PEOPLE, RECORD, write_same_owner
from words import Search

APART = re.compile(r"[_.-]+")
SQLITE = b"SQLite format 3\x00"
SIDES = ("wal", "shm", "journal")
SYNC_LIST = re.compile(r"\.sync_[0-9a-f]+\.db")
SYNC_COLUMNS = {"phash", "path"}
GZIP = b"\x1f\x8b"
HEAD = 8192
MOST = 32 << 20
TOO_LONG = f"not looked through to its end, because it holds more than {MOST >> 20} MiB"
PROGRAMS = ("skills", "plugins", "hooks", "installs", "runtime", "SOUL.md")
PLAIN = "deleted"
CHAT = "state.db"
CHATS = ("messages", "responses", "conversations")
WHO = ("user_id", "chat_id", "session_key", "display_name", "origin_json")
IN_CHATS = "session_id IN (SELECT id FROM sessions WHERE {})"
CACHES = ("audio_cache", "image_cache", "video_cache", "cache/audio", "cache/images", "cache/vision", "cache/videos")
FRAGILE = re.compile(r".*\.ya?ml|\.env")
SEARCH_TABLES = "SELECT name FROM sqlite_master WHERE type = 'table' AND sql LIKE '%USING fts5%'"
COLUMNS = "SELECT name FROM pragma_table_info(?)"
COUNT_HITS = "SELECT count(*), total({hit}) FROM messages"
DROP_NAMES = "UPDATE sessions SET {names} WHERE {chats}"
DROP_ROWS = "DELETE FROM {table} WHERE {test}"
CLEAN_COLUMN = "UPDATE OR REPLACE {table} SET {column} = cleaned({column}) WHERE changes({column})"
TIDY_SEARCH = "INSERT INTO {table}({table}) VALUES ('optimize')"
BUSY = 60
FEW = 20
SHARE = 0.05


def encoding_of(raw: bytes, search: Search) -> str:
    """Args:
        raw: the bytes of a text file. One that was cut in the middle of a letter is no whole UTF-8 any more.
        search: what finds the person.

    Returns:
        The encoding in which it names the person. Both of them give back every byte as it was.
    """
    with contextlib.suppress(UnicodeDecodeError):
        raw.decode()
        return "utf-8"
    if search.any.search(raw.decode(errors="surrogateescape")):
        return "utf-8"
    return "latin-1" if search.any.search(raw.decode("latin-1")) else "utf-8"


def clean_text(path: Path, search: Search) -> None:
    raw = path.read_bytes()
    coding = encoding_of(raw, search)
    text = raw.decode(coding, errors="surrogateescape")
    if path.parent.name == "memories":
        cleaned = search.entries(text)
    elif FRAGILE.fullmatch(path.name):
        lines = text.splitlines(keepends=True)
        cleaned = "".join(search.sure.sub(PLAIN, line) if search.about(line, "") else line for line in lines)
    else:
        cleaned = search.text(text)
    if cleaned != text:
        write_same_owner(path, cleaned.encode(coding, errors="surrogateescape"))


class TooLong(Exception):
    pass


def unpacked(path: Path) -> Iterator[str]:
    """Args:
        path: a packed file.

    Returns:
        Its lines.

    Raises:
        TooLong: when it holds more than MOST bytes. No byte behind them is kept, and of a line that was cut only
            whole words count.
    """
    left = MOST
    with gzip.open(path) as packed:
        while raw := packed.readline(left + 1):
            left -= len(raw)
            if left < 0:
                yield raw.rpartition(b" ")[0].decode(errors="replace")
                raise TooLong
            yield from raw.decode(errors="replace").splitlines()


def version(path: Path) -> str:
    with path.open("rb") as packed:
        return hashlib.file_digest(packed, "sha256").hexdigest()


def clean_packed(path: Path, search: Search) -> None:
    search.place = f"{search.file}, the whole packed file"
    found: dict[str, None] = {}
    try:
        for line in unpacked(path):
            if search.certainly(line):
                path.unlink()
                return
            if search.any.search(line):
                found[line.strip()] = None
    except (gzip.BadGzipFile, EOFError, zlib.error):
        note(search, search.closed)
        return
    except TooLong:
        if search.careful:
            search.long.add(search.file)
        elif search.decided(version(path), " | ".join([TOO_LONG, *map(search.near, found)]), False):
            path.unlink()
        return
    if search.about("\n".join(found), search.excerpts(found)):
        path.unlink()


def note(search: Search, files: set[Path]) -> None:
    """Args:
        search: what finds the person.
        files: the list the file it is at goes on, of those nobody could look into or look through, except programs and
            what another person said yes to.
    """
    if search.file.parts[0] not in (*PROGRAMS, PEOPLE):
        files.add(search.file)


def beside_database(path: Path) -> bool:
    base, _, kind = path.name.rpartition("-")
    return kind in SIDES and (path.parent / base).is_file()


def syncs(address: str) -> bool:
    with contextlib.closing(sqlite3.connect(address, timeout=BUSY, uri=True)) as db:
        return SYNC_COLUMNS <= set(columns_of(db, "metadata"))


def is_sync_list(path: Path) -> bool:
    """Args:
        path: a database.

    Returns:
        Whether it is the list in which the client of Nextcloud keeps what it synced, and not only named like it. The
        client locks its list while it works, so the first look takes no lock.
    """
    if not SYNC_LIST.fullmatch(path.name):
        return False
    address = path.absolute().as_uri()
    with contextlib.suppress(sqlite3.Error):
        if syncs(f"{address}?immutable=1"):
            return True
    return syncs(address)


def clean_file(path: Path, search: Search) -> None:
    """Args:
        path: a file.
        search: what finds the person. The sync list of Nextcloud is only named: a file name that is changed there makes
            the client bring the deleted file back.
    """
    with path.open("rb") as source:
        head = source.read(HEAD)
    if head.startswith(SQLITE):
        note(search, search.synced) if is_sync_list(path) else clean_database(path, search)
    elif head.startswith(GZIP):
        clean_packed(path, search)
    elif b"\0" not in head:
        note(search, search.long) if path.stat().st_size > MOST else clean_text(path, search)
    elif not beside_database(path):
        note(search, search.closed)


def plain_tables(db: sqlite3.Connection) -> list[str]:
    kinds = db.execute("PRAGMA table_list").fetchall()
    return [name for schema, name, kind, *_ in kinds if schema == "main" and kind == "table" and name[:7] != "sqlite_"]


def columns_of(db: sqlite3.Connection, table: str) -> list[str]:
    return sorted(name for (name,) in db.execute(COLUMNS, (table,)))


def quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def listed_columns(columns: list[str]) -> str:
    return ", ".join(map(quoted, columns))


def own_chats(db: sqlite3.Connection, test: str) -> str:
    """Args:
        db: a database.
        test: the function that decides about a chat.

    Returns:
        What finds every chat between one person and walle that passes; empty when this is no chat database.
    """
    known = set(columns_of(db, "sessions"))
    if not {*WHO, "id", "chat_type"} <= known or "session_id" not in columns_of(db, "messages"):
        return ""
    return f"chat_type = 'dm' AND {test}({listed_columns([*WHO])})"


def flooded(data: Path, search: Search) -> bool:
    """Args:
        data: the agent's data folder.
        search: what finds the person.

    Returns:
        Whether the certain words alone would take a great part of all chat messages. Then one of them is an ordinary
        phrase, or the contact of somebody who has no folder.
    """
    if not (data / CHAT).is_file():
        return False
    with contextlib.suppress(sqlite3.Error), contextlib.closing(sqlite3.connect(data / CHAT, timeout=BUSY)) as db:
        db.create_function("certainly", -1, search.certainly)
        chats = own_chats(db, "certainly")
        if chats:
            hit = f"certainly({listed_columns(columns_of(db, 'messages'))}) OR {IN_CHATS.format(chats)}"
            count, hits = db.execute(COUNT_HITS.format(hit=hit)).fetchone()
            return hits > FEW and hits > count * SHARE
    return False


def clean_chats(db: sqlite3.Connection, search: Search) -> None:
    """Args:
        db: a database. When it is the chat database, every message of a chat between the person and walle goes, and so
            does the first name on that chat.
        search: what finds the person.
    """
    chats = own_chats(db, "ends")
    if not chats:
        return
    search.place = f"{search.file}, a whole chat"
    db.create_function("ends", -1, search.chat)
    db.create_function("nameless", 1, search.nameless)
    db.execute(DROP_ROWS.format(table="messages", test=IN_CHATS.format(chats)))
    names = ", ".join(f"{column} = nameless({column})" for column in ("display_name", "origin_json"))
    db.execute(DROP_NAMES.format(names=names, chats=chats))


def clean_table(db: sqlite3.Connection, table: str) -> None:
    columns, own = columns_of(db, table), quoted(table)
    if table in CHATS:
        db.execute(DROP_ROWS.format(table=own, test=f"goes({listed_columns(columns)})"))
        return
    for column in map(quoted, columns):
        try:
            db.execute(CLEAN_COLUMN.format(table=own, column=column))
        except sqlite3.IntegrityError:
            db.execute(DROP_ROWS.format(table=own, test=f"changes({column})"))


def clean_database(path: Path, search: Search) -> None:
    with contextlib.closing(sqlite3.connect(path, timeout=BUSY, isolation_level=None)) as db:
        db.create_function("goes", -1, search.row)
        db.create_function("changes", 1, lambda value: search.value(value) != value)
        db.create_function("cleaned", 1, search.value)
        db.execute("PRAGMA secure_delete = ON")
        db.execute("BEGIN IMMEDIATE")
        clean_chats(db, search)
        for table in plain_tables(db):
            search.place = f"{search.file}, {table}"
            clean_table(db, table)
        db.execute("COMMIT")
        for (name,) in db.execute(SEARCH_TABLES).fetchall():
            db.execute(TIDY_SEARCH.format(table=quoted(name)))
        if db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            raise sqlite3.OperationalError("another program reads it, so deleted words may still lie beside it")


def clean_caches(data: Path) -> None:
    top = data.resolve()
    for folder in (top / name for name in CACHES):
        if folder.is_dir() and folder.resolve() == folder:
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


def clean_one(path: Path, data: Path, search: Search) -> None:
    """Args:
        path: a file.
        data: the agent's data folder.
        search: what finds the person; a file or folder that is named after them goes as a whole.
    """
    for part in [*reversed(search.file.parents[:-1]), search.file]:
        search.place = f"the whole {'folder' if (data / part).is_dir() else 'file'} {part}"
        if search.about(f"{part.name}\n{APART.sub(' ', part.name)}", "because of its name"):
            shutil.rmtree(data / part) if (data / part).is_dir() else path.unlink()
            return
    search.place = str(search.file)
    clean_file(path, search)


def sweep(data: Path, person: Path, search: Search) -> None:
    """Args:
        data: the agent's data folder.
        person: the folder of the person, which stays as it is.
        search: what finds the person. It knows afterwards what was left, and why.
    """
    clean_caches(data)
    for path in files_of(data, person):
        part = path.relative_to(data)
        search.enter(part, path.name == ASK or part.parts[0] in PROGRAMS or FRAGILE.fullmatch(path.name) is not None)
        try:
            if path.exists():
                clean_one(path, data, search)
        except (OSError, sqlite3.Error, ValueError, RecursionError) as error:
            search.failed.append(f"{part} ({error})")
