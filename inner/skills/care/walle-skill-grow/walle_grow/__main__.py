import argparse
import os
import sys
import time
import tomllib
from pathlib import Path

from walle_grow.box import Fork, make_room, work
from walle_grow.git import Git, GitError, Unanswered
from walle_grow.github import Github
from walle_grow.judge import GITHUB, OWNER, WALLE
from walle_grow.rules import RulesError
from walle_grow.state import Places, build

TURNS = {OWNER: "waits for the owner", WALLE: "waits for you", GITHUB: "waits for GitHub"}


def listed(state):
    """Args:
        state: the live state as built.

    Returns:
        One line for each pull request that keeps the rules, and one for each reason why another one does not.
    """
    if not state.joined and not state.waiting:
        return ["No pull request of yours is open."]
    lines = [f"keeps the rules: {pull.number} {pull.title}" for pull in state.joined]
    for pull, reasons in state.waiting:
        lines += [f"{TURNS[reason.who]}: {pull.number} {pull.title}: {reason.text}" for reason in reasons]
    return lines


def do(wish, settings):
    """Args:
        wish: work to open pull requests and show the live state, tell to only say how things stand.
        settings: where everything lies.

    Returns:
        What to say, and what went wrong.
    """
    places = Places(settings["site"], settings["owner"], settings["fork"], "main", "inner-live")
    token = os.environ["GITHUB_TOKEN"] if wish == "work" else ""
    try:
        git = Git(Path(settings["store"]))
        if wish == "work":
            make_room(git, places)
        github = Github(settings["api"], places.owner, token)
        state = build(git, github, places)
        if wish == "tell":
            return listed(state), []
        return [], work(Fork(git, places, token), github, state, time.strftime("%Y-%m-%d", time.gmtime()))
    except (GitError, RulesError, Unanswered) as error:
        return [], [str(error)]


def main(argv):
    """Args:
        argv: arguments of the job.

    Returns:
        The exit code. Work that goes well prints nothing, so that nobody gets a message.
    """
    parser = argparse.ArgumentParser(prog="walle_grow")
    parser.add_argument("wish", choices=["work", "tell"])
    parser.add_argument("places", type=Path, help="file that says where everything lies")
    values = parser.parse_args(argv)
    said, problems = do(values.wish, tomllib.loads(values.places.read_text(encoding="utf-8")))
    for line in said:
        print(line)
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
