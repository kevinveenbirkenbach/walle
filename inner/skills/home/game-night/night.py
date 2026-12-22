from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import tempfile
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from operator import itemgetter
from pathlib import Path

NAME_LIMIT = 20
CARD_LIMIT = 120
MOST = 1_000_000
WIN = "win"
POINTS = "points"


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
        Everybody on the first place; empty while nothing was entered.
    """
    return [row.player for row in table(night) if row.place == 1] if night["entries"] else []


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


def _tonight(state: dict) -> dict:
    if state["night"] is None:
        raise NightError("no night is on; start one first")
    return state["night"]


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
    raise NightError(f"{name} does not play tonight; players are {known}")


def start(state: dict, now: str) -> str:
    if state["night"] is not None:
        raise NightError("a night is already on; end it before you start the next one")
    state["night"] = {"started": now, "players": [], "entries": []}
    return "the night is on"


def add(state: dict, name: str) -> str:
    night = _tonight(state)
    name = unicodedata.normalize("NFC", name)
    if not _is_nickname(name):
        raise NightError(f"{name!r} is no nickname; use 1 to {NAME_LIMIT} letters and digits, with single spaces, dots or dashes between them")
    if any(_key(player) == _key(name) for player in night["players"]):
        raise NightError(f"{name} already plays; choose another nickname")
    night["players"].append(name)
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
    night = _tonight(state)
    if not night["entries"]:
        raise NightError("there is no entry to take back")
    entry = night["entries"].pop()
    return f"{entry['player']}: {_plural(entry['amount'], 'win' if entry['kind'] == WIN else 'point')} taken back"


def end(state: dict, now: str) -> str:
    """Args:
        state: everything the file holds; the night moves to the past ones.
        now: the time of the end.

    Returns:
        Who won.

    Raises:
        NightError: no night is on.
    """
    night = _tonight(state)
    first = winners(night)
    state["past"].append({**night, "ended": now})
    state["night"] = None
    if not first:
        return "the night is over, nobody scored"
    return f"the night is over, {' and '.join(first)} won"


def _every_night(state: dict) -> list[dict]:
    return [*state["past"], *([state["night"]] if state["night"] else [])]


def _without(rows: list, wanted: str, name: Callable[[object], str]) -> list:
    return [row for row in rows if _key(name(row)) != wanted]


def forget(state: dict, name: str) -> str:
    """Args:
        state: everything the file holds; the player leaves tonight and every past night.
        name: the player who asked.

    Returns:
        That the player is gone.

    Raises:
        NightError: no night knows the player.
    """
    wanted = _key(name)
    nights = _every_night(state)
    if wanted not in {_key(player) for night in nights for player in night["players"]}:
        raise NightError(f"{name} is in no night, nothing to delete")
    for night in nights:
        night["players"] = _without(night["players"], wanted, str)
        night["entries"] = _without(night["entries"], wanted, itemgetter("player"))
    state["past"] = [night for night in state["past"] if night["players"]]
    return "the player is deleted from every night"


def _show(state: dict) -> str:
    night = _tonight(state)
    if not night["players"]:
        raise NightError("nobody plays yet; add a player first")
    return "\n".join(f"{row.place}. {describe(row)}" for row in table(night))


def read(path: Path) -> dict:
    """Args:
        path: the state file.

    Returns:
        The night that is on, or None, and the past nights.

    Raises:
        NightError: the file is missing, unreadable or malformed.
    """
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise NightError(f"the file {path} is missing; start a night, which creates it") from error
    except (OSError, ValueError) as error:
        raise NightError(f"the file {path} cannot be read: {error}") from error
    if not isinstance(state, dict) or set(state) != {"night", "past"}:
        raise NightError(f"the file {path} holds no game night; move it away and start again")
    return state


def write(path: Path, state: dict) -> None:
    """Args:
        path: the state file, replaced by rename and readable for its owner only.
        state: what it holds next.
    """
    handle, draft = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(state, out, ensure_ascii=False, indent=1)
        os.replace(draft, path)
    except BaseException:
        os.unlink(draft)
        raise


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
    for name, text in (("start", "start a night"), ("undo", "take the last entry back"), ("table", "print the table"), ("card", "print the table as one short line"), ("end", "end the night and say who won")):
        commands.add_parser(name, help=text)
    for name, text in (("add", "add a player by nickname"), ("win", "add one win"), ("points", "add points"), ("forget", "delete a player from every night")):
        command = commands.add_parser(name, help=text)
        command.add_argument("player")
        if name == "points":
            command.add_argument("amount", type=int)
    return parser


def act(arguments: argparse.Namespace, now: str) -> str:
    """Args:
        arguments: the parsed command line.
        now: the time as text.

    Returns:
        The line walle repeats.

    Raises:
        NightError: the command does not fit what the file holds.
    """
    path, command = arguments.file, arguments.command
    fresh = command == "start" and not path.exists()
    state = {"night": None, "past": []} if fresh else read(path)
    if command in ("table", "card"):
        return _show(state) if command == "table" else card(_tonight(state))
    if command in (WIN, POINTS):
        line = enter(state, arguments.player, command, 1 if command == WIN else arguments.amount)
    elif command in ("start", "end"):
        line = {"start": start, "end": end}[command](state, now)
    elif command == "undo":
        line = undo(state)
    else:
        line = {"add": add, "forget": forget}[command](state, arguments.player)
    write(path, state)
    return line


def main(argv: list[str]) -> int:
    """Args:
        argv: --file <state file> and a command.

    Returns:
        0 when the command took effect, 1 when it was refused.
    """
    arguments = _parser().parse_args(argv)
    try:
        with _locked(arguments.file.absolute().parent):
            line = act(arguments, datetime.now(UTC).isoformat(timespec="seconds"))
    except (NightError, OSError) as error:
        sys.stderr.write(f"game-night: {error}\n")
        return 1
    sys.stdout.write(f"{line}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
