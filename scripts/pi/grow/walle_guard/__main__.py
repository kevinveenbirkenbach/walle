import argparse
import fcntl
import sys
import tomllib
from pathlib import Path

from walle_grow.git import Git, GitError, Unanswered
from walle_grow.github import Github
from walle_grow.rules import RulesError
from walle_grow.state import Places

from walle_guard.box import Box, BoxError
from walle_guard.control import ControlError, show, turn_off, turn_on
from walle_guard.guard import Guard, World
from walle_guard.program import Program
from walle_guard.store import Store

HOME = Path(__file__).resolve().parents[1]


def guard_of(values):
    """Args:
        values: arguments of the program.

    Returns:
        The watcher with everything it talks to.
    """
    settings = tomllib.loads(values.settings.read_text(encoding="utf-8"))
    git = Git(values.var / "owner.git")
    world = World(
        git=git,
        github=Github(settings["api"], settings["owner"], ""),
        places=Places(settings["site"], settings["owner"], settings["fork"], "main", "inner-live"),
        box=Box(values.instance, values.project, settings),
        program=Program(git, HOME),
    )
    return Guard(world, Store(values.var), settings)


def act(values):
    """Args:
        values: arguments of the program.

    Returns:
        What to tell the owner, "" when nobody asked.
    """
    guard = guard_of(values)
    if values.wish == "status":
        return show(guard)
    with (values.var / "lock").open("w", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ControlError("This program works already") from error
        if values.wish == "look":
            guard.look()
            return ""
        return turn_on(guard, values.news) if values.wish == "on" else turn_off(guard)


def main(argv):
    """Args:
        argv: arguments of the program.

    Returns:
        The exit code.
    """
    parser = argparse.ArgumentParser(prog="walle_guard")
    parser.add_argument("wish", choices=["look", "on", "off", "status"])
    parser.add_argument("--instance", required=True, help="Incus instance walle lives in")
    parser.add_argument("--project", required=True, help="Incus project of that instance")
    parser.add_argument("--settings", required=True, type=Path, help="settings of this program")
    parser.add_argument("--var", required=True, type=Path, help="folder for its memory")
    parser.add_argument("--news", default="", help="messenger that brings the messages")
    try:
        said = act(parser.parse_args(argv))
    except (BoxError, ControlError, GitError, RulesError, Unanswered) as error:
        print(f"{error}.")
        return 1
    if said:
        print(said)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
