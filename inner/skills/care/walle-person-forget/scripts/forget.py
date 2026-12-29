#!/usr/bin/env python3
from __future__ import annotations

import argparse
import datetime
import json
import re
import shutil
import sqlite3
import sys
import time
from collections.abc import Iterable
from pathlib import Path

from record import (
    ASK,
    CONSENT,
    MARKS,
    PEOPLE,
    RECORD,
    Refused,
    listed,
    read_list,
    repair,
    save_list,
    words_of,
    words_of_others,
    write_same_owner,
)
from traces import MOST, flooded, sweep
from words import Search, certain

ALL = "all"
NONE = "none"
RANGE = re.compile(r"(\d{1,6})(?:-(\d{1,6}))?")
MANY = 5
QUESTION = """Somebody wants to be forgotten. They said yes at {consent}.
These places may be about them, or about somebody or something else.
Which of them are about this person? Answer with all, none, or numbers such as 1,3-5.

"""
OTHERWISE = "\nHere the word is written in another way than their name, so it is often an ordinary word:\n\n"
OUTSIDE = (
    "look yourself: only walle's data folder was searched, neither his files in Nextcloud nor the database server "
    "PostgreSQL nor the logs of the programs beside it"
)
MISSED = "not searched: "
INVENTED = "19700101T000000Z"
NOBODY = "@nobody:walle-backup.invalid"
REHEARSAL = "rehearsal.md"


def gathered(paths: Iterable[Path]) -> str:
    """Args:
        paths: files.

    Returns:
        Their names; many files of one folder are counted.
    """
    folders: dict[Path, list[str]] = {}
    for path in sorted(paths):
        folders.setdefault(path.parent, []).append(str(path))
    return ", ".join(
        f"{len(names)} files in {folder}" if len(names) > MANY else ", ".join(names)
        for folder, names in folders.items()
    )


def advice(data: Path, consent: str, search: Search) -> list[str]:
    """Args:
        data: the agent's data folder.
        consent: the time of the person's consent.
        search: what was found and left.

    Returns:
        What walle has to look for himself, one line each.
    """
    own = words_of(data / PEOPLE / consent / RECORD)
    shared = sum(word.casefold() in search.others for word in own)
    tops = ", ".join(sorted({path.parts[0] for path in search.kept}))
    lines = {
        f"the record of {consent} names nobody, so only the time of the consent could be looked for": not own,
        f"somebody else has {shared} names or contacts of {consent} too, so those entries stayed": shared,
        f"programs and settings lose only what is certain, and another name or number of the person stands there too: {tops}": tops,
        f"nobody can search these files for a name: {gathered(search.closed)}": search.closed,
        f"the Nextcloud client drops the names of deleted files at its next sync; never change its list yourself: {gathered(search.synced)}": search.synced,
        f"not looked through, because they hold more than {MOST >> 20} MiB: {gathered(search.long)}": search.long,
    }
    return [*(f"look yourself: {line}" for line, true in lines.items() if true), OUTSIDE]


def ask(folder: Path, search: Search, left: set[str]) -> None:
    """Args:
        folder: the folder of the person.
        search: what was found. The places that need a decision go into two files: one for the owner to read, and one
            that knows them again, and the words that led to them.
        left: the places the owner decided about already; they stay and are not asked about again.
    """
    (folder / MARKS).unlink(missing_ok=True)
    places = sorted(search.open.items(), key=lambda place: place[1])
    lines = [f"{number}  {text}\n" for number, (_, (_, text)) in enumerate(places, 1)]
    alike = sum(not other for other, _ in search.open.values())
    if alike < len(lines):
        lines.insert(alike, OTHERWISE)
    question = QUESTION.format(consent=folder.name) + "".join(lines)
    write_same_owner(folder / ASK, question.encode(errors="replace"))
    marks = {"marks": [mark for mark, _ in places], "left": sorted(left), "words": sorted(search.words), "doubted": search.doubted}
    write_same_owner(folder / MARKS, json.dumps(marks).encode())


def look(data: Path, consent: str, asked: Iterable[str]) -> Search:
    """Args:
        data: the agent's data folder.
        consent: the time of the person's consent.
        asked: the words of an open question. When somebody else got one of them since then, the places with it stay a
            question; a full name or a contact would be deleted without one, so that is left alone.

    Returns:
        What finds the person.
    """
    others = words_of_others(data, consent)
    own = words_of(data / PEOPLE / consent / RECORD)
    unsure = {word for word in asked if not certain(word)}
    return Search({word for word in own if word in unsure or word.casefold() not in others}, consent, others)


def strip(folder: Path) -> None:
    for path in folder.iterdir():
        if path.name != RECORD:
            shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()


def clear(data: Path, consent: str, search: Search) -> list[str]:
    """Args:
        data: the agent's data folder.
        consent: the time of consent of a person who has a folder with a record.
        search: what finds the person.

    Returns:
        What walle has to look for himself. Everything certain is gone. The record stays as long as the owner has to
        decide about a place, or a file could not be searched.
    """
    folder = data / PEOPLE / consent
    if flooded(data, search):
        search.ask_about_everything()
    sweep(data, folder, search)
    said = advice(data, consent, search)
    strip(folder)
    if search.open:
        ask(folder, search, set())
    elif not search.failed:
        shutil.rmtree(folder)
    return said


def add(data: Path) -> Path:
    """Args:
        data: the agent's data folder.

    Returns:
        The new folder of a person who just said yes, named after this moment.

    Raises:
        Refused: when the folder of all people is a link, so that nobody in it could be forgotten again.
    """
    people = unlinked(data, PEOPLE)
    while True:
        folder = people / time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        try:
            folder.mkdir(mode=0o700, parents=True)
            return folder
        except FileExistsError:
            time.sleep(1)


def unlinked(data: Path, part: str) -> Path:
    """Args:
        data: the agent's data folder.
        part: a folder in it.

    Returns:
        The path of the folder.

    Raises:
        Refused: when a link leads from there to another place, where nothing may be deleted.
    """
    if (data / part).resolve() != data.resolve() / part:
        raise Refused(f"{data / part} is a link or lies behind one; put the real folder there and run this step again")
    return data / part


def folder_of(data: Path, consent: str) -> Path:
    """Args:
        data: the agent's data folder.
        consent: the time of the person's consent.

    Returns:
        The folder of the person.

    Raises:
        Refused: when nobody consented at that time, or the folder is a link.
    """
    if not CONSENT.match(consent):
        raise Refused(f"{consent} is no time of consent such as 20260814T193207Z")
    if not (data / PEOPLE / consent).is_dir():
        raise Refused(f"nobody in {data / PEOPLE} consented at {consent}")
    return unlinked(data, f"{PEOPLE}/{consent}")


def stop_at_failed(search: Search, consent: str) -> None:
    if search.failed:
        raise Refused(
            f"{consent} is not gone yet, because these files could not be searched: {', '.join(search.failed)}; "
            "wait until no program uses them, or repair them, and run this step again"
        )


def result(consent: str, search: Search) -> str:
    if search.open:
        return f"ask: {len(search.open)} places may be about {consent} or not; {PEOPLE}/{consent}/{ASK} lists them"
    return f"gone: the person who consented at {consent}"


def withdraw(data: Path, consent: str) -> list[str]:
    """Args:
        data: the agent's data folder.
        consent: the time of the person's consent.

    Returns:
        Whether the person is gone or the owner has to decide first, and what walle has to look for himself.

    Raises:
        Refused: when nobody consented at that time or a file could not be searched. The other files are done.
    """
    folder_of(data, consent)
    search = look(data, consent, ())
    save_list(data, {consent: datetime.date.today().isoformat()})
    said = clear(data, consent, search)
    stop_at_failed(search, consent)
    return [result(consent, search), *said]


def picked(text: str, marks: list[str]) -> set[str]:
    """Args:
        text: the answer of the owner: all, none, or numbers such as 1,3-5.
        marks: the places the owner was asked about, in the order of the list.

    Returns:
        The places that are about the person.

    Raises:
        Refused: when the answer is something else or names a number that is not on the list.
    """
    if text in (ALL, NONE):
        return set(marks) if text == ALL else set()
    found: set[str] = set()
    for part in text.split(","):
        match = RANGE.fullmatch(part.strip())
        first, last = (int(match[1]), int(match[2] or match[1])) if match else (0, 0)
        if not 1 <= first <= last <= len(marks):
            raise Refused(f"'{part}' is neither all nor none nor a number of the {len(marks)} places on the list")
        found.update(marks[first - 1 : last])
    return found


def answer(data: Path, consent: str, text: str) -> list[str]:
    """Args:
        data: the agent's data folder.
        consent: the time of the person's consent.
        text: the answer of the owner about the listed places.

    Returns:
        Whether the person is gone, and what walle has to look for himself. The places the owner did not name stay. A
        place that is new or stands elsewhere since the list was made is a new question, and the record stays for it.

    Raises:
        Refused: when nobody was asked, the answer makes no sense or a file could not be searched.
    """
    folder = folder_of(data, consent)
    if not (folder / MARKS).is_file():
        raise Refused(f"there is no open question about {consent}; run withdraw first")
    asked = json.loads((folder / MARKS).read_text(encoding="utf-8"))
    search = look(data, consent, asked["words"])
    search.chosen = picked(text, asked["marks"])
    left = {*asked["left"], *asked["marks"]} - search.chosen
    if asked["doubted"]:
        search.ask_about_everything()
    sweep(data, folder, search)
    stop_at_failed(search, consent)
    search.open = {mark: place for mark, place in search.open.items() if mark not in left}
    said = advice(data, consent, search)
    if search.open:
        ask(folder, search, left)
    else:
        shutil.rmtree(folder)
    return [result(consent, search), *said]


def apply(data: Path, text: str) -> list[str]:
    """Args:
        data: the agent's data folder, as an old copy brought it back.
        text: the deletion list.

    Returns:
        How many people of the list were in the copy and are gone now, who still waits for the owner, which files could
        not be searched, and what is left to look for.

    Raises:
        Refused: when the list is wrong, or the folder of somebody on it is a link. Nobody is deleted then.
    """
    entries = read_list(text)
    unlinked(data, PEOPLE).mkdir(mode=0o700, exist_ok=True)
    save_list(data, entries)
    here = [consent for consent in listed(data) if unlinked(data, f"{PEOPLE}/{consent}").is_dir()]
    gone, waiting, said = 0, [], []
    for consent in here:
        repair(data / PEOPLE / consent / RECORD)
        search = look(data, consent, ())
        said += clear(data, consent, search)
        gone += not (search.open or search.failed)
        waiting += [result(consent, search)] if search.open else []
        waiting += [f"{MISSED}{', '.join(search.failed)}"] if search.failed else []
    return [f"gone: {gone}", *dict.fromkeys([*waiting, *said])]


def rehearse(data: Path, text: str) -> list[str]:
    """Args:
        data: the agent's data folder in a box that is thrown away afterwards.
        text: the deletion list.

    Returns:
        What apply says. An invented person was added first, so every file was searched even with an empty list.

    Raises:
        Refused: when a file could not be searched or the invented person left a trace.
    """
    folder = data / PEOPLE / INVENTED
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    (folder / RECORD).write_text(json.dumps({"names": [], "contacts": [NOBODY]}), encoding="utf-8")
    trace = data / REHEARSAL
    trace.write_text(f"{NOBODY} was here\n", encoding="utf-8")
    said = apply(data, f"{text}{INVENTED},1970-01-01\n")
    missed = [line for line in said if line.startswith(MISSED)]
    if missed:
        raise Refused("; ".join(missed))
    if (folder / MARKS).is_file():
        answer(data, INVENTED, NONE)
    if folder.exists() or trace.read_text(encoding="utf-8"):
        raise Refused("a deletion left something of an invented person")
    return said


def steps() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="forget.py")
    parser.add_argument("--data", required=True, type=Path)
    known = parser.add_subparsers(dest="step", required=True)
    known.add_parser("add")
    known.add_parser("withdraw").add_argument("consent")
    reply = known.add_parser("answer")
    reply.add_argument("consent")
    reply.add_argument("places")
    for name in ("apply", "rehearse"):
        known.add_parser(name).add_argument("list")
    return parser


def carry_out(args: argparse.Namespace) -> list[str]:
    if not args.data.is_dir():
        raise Refused(f"{args.data} is no folder")
    if args.step == "add":
        return [str(add(args.data))]
    if args.step == "withdraw":
        return withdraw(args.data, args.consent)
    if args.step == "answer":
        return answer(args.data, args.consent, args.places)
    text = sys.stdin.read() if args.list == "-" else Path(args.list).read_text(encoding="utf-8")
    return apply(args.data, text) if args.step == "apply" else rehearse(args.data, text)


def main() -> None:
    try:
        print(*carry_out(steps().parse_args()), sep="\n")
    except (Refused, OSError, ValueError, sqlite3.Error) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
