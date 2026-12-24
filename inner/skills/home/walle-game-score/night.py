from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

NAME_LIMIT = 20
CARD_LIMIT = 120
MOST = 1_000_000
WIN = "win"
POINTS = "points"
ADD = "add"
NAMED = (ADD, WIN, POINTS, "forget")
DRAFT_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_TRUNC


class NightError(Exception):
    pass


@dataclass(frozen=True)
class Row:
    place: int
    player: str
    wins: int
    points: int


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def describe(row: Row) -> str:
    """Args:
        row: one line of the table.

    Returns:
        The player with wins and points, a part that is zero left out.
    """
    parts = [_plural(row.wins, "win")] if row.wins else []
    if row.points or not parts:
        parts.append(_plural(row.points, "point"))
    return f"{row.player} {', '.join(parts)}"


def table(night: dict) -> list[Row]:
    """Args:
        night: a night with its players and entries.

    Returns:
        The players, more wins first, then more points; equal players share a place.
    """
    score = {player: [0, 0] for player in night["players"]}
    for entry in night["entries"]:
        score[entry["player"]][0 if entry["kind"] == WIN else 1] += entry["amount"]
    order = sorted(score.items(), key=lambda item: (-item[1][0], -item[1][1], item[0].casefold()))
    rows: list[Row] = []
    for index, (player, (wins, points)) in enumerate(order, start=1):
        same = bool(rows) and (rows[-1].wins, rows[-1].points) == (wins, points)
        rows.append(Row(rows[-1].place if same else index, player, wins, points))
    return rows


def winners(night: dict) -> list[str]:
    """Args:
        night: a night with its players and entries.

    Returns:
        Everybody on the first place; empty while nobody scored.
    """
    scored = any(entry["kind"] != ADD for entry in night["entries"])
    return [row.player for row in table(night) if row.place == 1] if scored else []


def card(night: dict) -> str:
    """Args:
        night: a night with its players and entries.

    Returns:
        The table as one line that fits on a card of walle-screen; players who do not fit are counted at the end.
    """
    shown = [f"{row.place}. {describe(row)}" for row in table(night)]
    for count in range(len(shown), 0, -1):
        rest = len(shown) - count
        line = " | ".join(shown[:count] + ([f"+{rest} more"] if rest else []))
        if len(line) <= CARD_LIMIT:
            return line
    raise NightError("nobody plays yet; add a player first")


def _last(state: dict) -> dict:
    if state["night"] is None:
        raise NightError("there is no night; start one first")
    return state["night"]


def _tonight(state: dict) -> dict:
    night = _last(state)
    if night["ended"]:
        raise NightError("the night is over; undo takes the end back, start begins the next night and deletes this one")
    return night


def _key(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def _is_nickname(name: str) -> bool:
    words = re.split("[ .-]", name)
    letters = all(char.isalnum() or unicodedata.category(char).startswith("M") for word in words for char in word)
    return len(name) <= NAME_LIMIT and letters and all(word[:1].isalnum() for word in words)


def _player(night: dict, name: str) -> str:
    for player in night["players"]:
        if _key(player) == _key(name):
            return player
    known = ", ".join(night["players"]) if night["players"] else "nobody yet"
    raise NightError(f"{name} does not play; players are {known}")


def start(state: dict, now: str) -> str:
    if state["night"] is not None and not state["night"]["ended"]:
        raise NightError("a night is already on; end it before you start the next one")
    state["night"] = {"started": now, "ended": "", "players": [], "entries": []}
    return "the night is on"


def add(state: dict, name: str) -> str:
    night = _tonight(state)
    name = unicodedata.normalize("NFC", name)
    if not _is_nickname(name):
        raise NightError(f"{name!r} is no nickname; use 1 to {NAME_LIMIT} letters and digits, with single spaces, dots or dashes between them")
    if any(_key(player) == _key(name) for player in night["players"]):
        raise NightError(f"{name} already plays; choose another nickname")
    night["players"].append(name)
    night["entries"].append({"player": name, "kind": ADD, "amount": 0})
    return f"{name} plays"


def enter(state: dict, name: str, kind: str, amount: int) -> str:
    """Args:
        state: everything the file holds; the night gets one more entry.
        name: the player.
        kind: win or points.
        amount: how many.

    Returns:
        What was entered, for the player to check.

    Raises:
        NightError: no night is on, the player is unknown or the amount is out of range.
    """
    night = _tonight(state)
    player = _player(night, name)
    if not amount or abs(amount) > MOST:
        raise NightError(f"{amount} points cannot be entered; use a whole number other than 0, at most {MOST}")
    night["entries"].append({"player": player, "kind": kind, "amount": amount})
    return f"{player}: {_plural(amount, 'win' if kind == WIN else 'point')} entered"


def undo(state: dict) -> str:
    """Args:
        state: everything the file holds; the night loses its newest entry or player, or its end when it is over.

    Returns:
        What was taken back.

    Raises:
        NightError: there is no night or no entry.
    """
    night = _last(state)
    if night["ended"]:
        night["ended"] = ""
        return "the end is taken back, the night is on again"
    if not night["entries"]:
        raise NightError("there is no entry to take back")
    entry = night["entries"].pop()
    if entry["kind"] == ADD:
        night["players"].remove(entry["player"])
        return f"{entry['player']} does not play any more"
    return f"{entry['player']}: {_plural(entry['amount'], 'win' if entry['kind'] == WIN else 'point')} taken back"


def end(state: dict, now: str) -> str:
    """Args:
        state: everything the file holds; the night stays until the next one starts.
        now: the time of the end.

    Returns:
        Who won.

    Raises:
        NightError: no night is on.
    """
    night = _tonight(state)
    first = winners(night)
    night["ended"] = now
    if not first:
        return "the night is over, nobody scored"
    return f"the night is over, {' and '.join(first)} won"


def forget(state: dict, name: str) -> str:
    """Args:
        state: everything the file holds; the player leaves it with every entry.
        name: the player who asked.

    Returns:
        That the player is gone.

    Raises:
        NightError: the night does not know the player.
    """
    night = _last(state)
    player = _player(night, name)
    night["players"].remove(player)
    night["entries"] = [entry for entry in night["entries"] if entry["player"] != player]
    return "the player is deleted"


def _show(night: dict) -> str:
    if not night["players"]:
        raise NightError("nobody plays yet; add a player first")
    return "\n".join(f"{row.place}. {describe(row)}" for row in table(night))


def read(path: Path) -> dict:
    """Args:
        path: the state file.

    Returns:
        The night that is on or was the last one, or None.

    Raises:
        NightError: the file is missing, unreadable or malformed.
    """
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise NightError(f"the file {path} is missing; start a night, which creates it") from error
    except (OSError, ValueError) as error:
        raise NightError(f"the file {path} cannot be read: {error}") from error
    if not isinstance(state, dict) or set(state) != {"night"}:
        raise NightError(f"the file {path} holds no game night; move it away and start again")
    return state


def write(path: Path, state: dict) -> None:
    """Args:
        path: the state file, replaced by rename and readable for its owner only; a draft left by a power cut is overwritten.
        state: what it holds next.
    """
    draft = path.with_name(f".{path.name}.draft")
    with os.fdopen(os.open(draft, DRAFT_FLAGS, 0o600), "w", encoding="utf-8") as out:
        json.dump(state, out, ensure_ascii=False, indent=1)
    os.replace(draft, path)


@contextmanager
def _locked(folder: Path) -> Iterator[None]:
    descriptor = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="night.py", description="Keep the score of a game night.")
    parser.add_argument("--file", type=Path, required=True, help="the state file")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("start", "start a night"), ("undo", "take the last entry back"), ("table", "print the table of this night or the last one"), ("card", "print the same as one short line"), ("end", "end the night and say who won")):
        commands.add_parser(name, help=text)
    for name, text in (("add", "add a player by nickname"), ("win", "add one win"), ("points", "add points"), ("forget", "delete a player and every entry")):
        command = commands.add_parser(name, help=f"{text}; the nickname comes on standard input")
        if name == "points":
            command.add_argument("amount", type=int)
    return parser


def act(arguments: argparse.Namespace, player: str, now: str) -> str:
    """Args:
        arguments: the parsed command line.
        player: the nickname, empty for a command without one.
        now: the time as text.

    Returns:
        The line walle repeats.

    Raises:
        NightError: the command does not fit what the file holds.
    """
    path, command = arguments.file, arguments.command
    fresh = command == "start" and not path.exists()
    state = {"night": None} if fresh else read(path)
    if command in ("table", "card"):
        return {"table": _show, "card": card}[command](_last(state))
    if command in (WIN, POINTS):
        line = enter(state, player, command, 1 if command == WIN else arguments.amount)
    elif command in ("start", "end"):
        line = {"start": start, "end": end}[command](state, now)
    elif command == "undo":
        line = undo(state)
    else:
        line = {"add": add, "forget": forget}[command](state, player)
    write(path, state)
    return line


def main(argv: list[str]) -> int:
    """Args:
        argv: --file <state file> and a command. A nickname comes on standard input.

    Returns:
        0 when the command took effect, 1 when it was refused.
    """
    arguments = _parser().parse_args(argv)
    player = sys.stdin.read().removesuffix("\n") if arguments.command in NAMED else ""
    try:
        with _locked(arguments.file.absolute().parent):
            line = act(arguments, player, datetime.now(UTC).isoformat(timespec="seconds"))
    except (NightError, OSError) as error:
        sys.stderr.write(f"game-night: {error}\n")
        return 1
    sys.stdout.write(f"{line}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
