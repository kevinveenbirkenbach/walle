import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from walle_grow.changes import files
from walle_grow.git import TooLarge, Unanswered
from walle_grow.judge import GITHUB, OWNER, UNREADABLE, WALLE, Base, Reason
from walle_grow.look import Look
from walle_grow.pages import SKILL, strays
from walle_grow.rules import rules_of

OWNERS = "refs/owner/main"
LARGE = "refs/large"
LARGEST_STORE = 1024 * 1024 * 1024
TOO_NEW = "GitHub has not sent its newest commit yet. That comes by itself."
FULL = "walle's pull requests fill the space they may take. make grow-off and then make grow-on empties it."
NOBODY = {
    "GIT_AUTHOR_NAME": "walle-skill-grow",
    "GIT_AUTHOR_EMAIL": "walle-skill-grow@localhost",
    "GIT_COMMITTER_NAME": "walle-skill-grow",
    "GIT_COMMITTER_EMAIL": "walle-skill-grow@localhost",
}


@dataclass(frozen=True)
class Places:
    """Args:
        site: address in front of every repository.
        owner: repository of the owner, such as name/walle.
        fork: repository of walle.
        main: branch that holds what the owner merged.
        live: branch of the fork that holds the live state.
    """

    site: str
    owner: str
    fork: str
    main: str
    live: str

    def address(self, repository):
        """Args:
            repository: name of a repository.

        Returns:
            Where git finds it.
        """
        return f"{self.site}/{repository}.git"


@dataclass(frozen=True)
class State:
    """Args:
        main: newest commit of the owner's main.
        commit: the live state built on it.
        joined: the pull requests in it, in the order of their numbers.
        waiting: each other pull request of the fork with its reasons.
    """

    main: str
    commit: str
    joined: tuple
    waiting: tuple


@dataclass(frozen=True)
class Facts:
    """Args:
        main: newest commit of the owner's main.
        looked: each open pull request with the files it changes when it may join, and why it waits when not.
    """

    main: str
    looked: tuple


@dataclass(frozen=True)
class Wish:
    """Args:
        there: name in the repository of somebody else.
        here: name for it in this one.
        commit: the commit it stands for.
        most: bytes this repository may take before nothing more comes.
    """

    there: str
    here: str
    commit: str
    most: int


@dataclass(frozen=True)
class Draft:
    """Args:
        commit: the live state so far.
        tree: every file of it.
    """

    commit: str
    tree: dict


def fetch(git, places, pulls):
    """Args:
        git: repository to fetch into.
        places: where everything lies.
        pulls: pull requests.

    Returns:
        The newest commit of the owner's main, and why nobody can look at a pull request, for each one that is not here.
    """
    git.tidy()
    address = places.address(places.owner)
    shown = git.heads(address, "refs/pull/*/head")
    named = {pull: f"refs/pull/{pull.number}" for pull in pulls if f"refs/pull/{pull.number}/head" in shown}
    git.fetch(address, {f"refs/heads/{places.main}": OWNERS})
    there = held(git, "refs/pull")
    for old in there.keys() - set(named.values()):
        git.raw("update-ref", "-d", old)
    away = {}
    for pull in sorted(named, key=lambda pull: pull.state != "open"):
        if there.get(named[pull]) != pull.head:
            away[pull] = bring(git, address, wish_for(pull, named[pull]))
    there = held(git, "refs/pull")
    late = {pull: Reason(GITHUB, TOO_NEW) for pull in pulls if there.get(named.get(pull)) != pull.head}
    return git.text("rev-parse", OWNERS), {pull: away.get(pull) or reason for pull, reason in late.items()}


def wish_for(pull, name):
    """Args:
        pull: a pull request.
        name: name for it here.

    Returns:
        What to ask for. Closed ones, which only serve for comparing, take at most half of the space.
    """
    return Wish(f"{name}/head", name, pull.head, LARGEST_STORE if pull.state == "open" else LARGEST_STORE // 2)


def bring(git, address, wish):
    """Args:
        git: repository to fetch into; the owner's main is in it.
        address: repository to read from.
        wish: what is not here yet.

    Returns:
        Why it does not come, or None. What was too large is not asked for again.
    """
    mark = f"{LARGE}/{wish.commit}"
    if mark in held(git, LARGE):
        return Reason(WALLE, UNREADABLE)
    if git.weight() > wish.most:
        return Reason(OWNER, FULL)
    try:
        git.fetch(address, {wish.there: wish.here})
    except TooLarge:
        git.raw("update-ref", mark, OWNERS)
        return Reason(WALLE, UNREADABLE)
    except Unanswered:
        return Reason(GITHUB, TOO_NEW)
    return None


def held(git, below):
    """Args:
        git: a repository.
        below: where the names begin.

    Returns:
        The commit it holds for each name.
    """
    rows = git.text("for-each-ref", "--format=%(refname) %(objectname)", below).splitlines()
    return dict(row.split(" ") for row in rows)


def clash(tree, change, found):
    """Args:
        tree: every file of the live state so far.
        change: a change of the next pull request.
        found: all its changes.

    Returns:
        Whether the live state no longer has what this change starts from.
    """
    there = tree.get(change.path)
    if there == change.new:
        return False
    if there != change.old:
        return True
    if change.new is None:
        return False
    left = tree.keys() - {each.path for each in found if each.new is None}
    folders = [str(parent) for parent in PurePosixPath(change.path).parents]
    return any(folder in left for folder in folders) or any(path.startswith(f"{change.path}/") for path in left)


def twins(tree):
    """Args:
        tree: every file of a live state.

    Returns:
        Names of skills that two folders have.
    """
    found = [PurePosixPath(path).parent.name for path in tree if PurePosixPath(path).name == SKILL]
    return {name for name in found if found.count(name) > 1}


def changed(tree, found):
    """Args:
        tree: every file before.
        found: what changes.

    Returns:
        Every file after.
    """
    touched = {change.path for change in found}
    kept = {path: one for path, one in tree.items() if path not in touched}
    return kept | {change.path: change.new for change in found if change.new is not None}


def join(git, draft, pull, found, date):
    """Args:
        git: repository that holds both.
        draft: the live state so far.
        pull: the next pull request.
        found: every file it changes.
        date: seconds that every joining carries.

    Returns:
        The live state with it, or the reason why it does not fit.
    """
    apart = [change.path for change in found if clash(draft.tree, change, found)]
    if apart:
        return Reason(WALLE, f"It does not fit: {apart[0]} changed meanwhile, on your main or in an earlier pull request.")
    tree = changed(draft.tree, found)
    double = sorted(twins(tree) - twins(draft.tree))
    if double:
        return Reason(OWNER, f"Its skill {double[0]} would hide another one of the same name.")
    alone = sorted(strays(tree) - strays(draft.tree))
    if alone:
        return Reason(OWNER, f"{alone[0]} would lie in no skill, and Hermes would take it for one.")
    return Draft(joined_commit(git, draft.commit, pull, found, date), tree)


def joined_commit(git, before, pull, found, date):
    """Args:
        git: repository that holds both.
        before: the live state so far.
        pull: the pull request that joins it.
        found: every file it changes.
        date: seconds that every joining carries.

    Returns:
        The new commit. Nothing in it depends on the computer or the hour.
    """
    gone = "0" * 40
    lines = [f"{one.new.mode} {one.new.blob}\t{one.path}" if one.new else f"0 {gone}\t{one.path}" for one in found]
    with tempfile.TemporaryDirectory() as folder:
        index = {"GIT_INDEX_FILE": str(Path(folder) / "index")}
        git.raw("read-tree", before, extra=index)
        git.raw("update-index", "-z", "--index-info", given="".join(f"{line}\0" for line in lines).encode(), extra=index)
        tree = git.text("write-tree", extra=index)
    dates = {"GIT_AUTHOR_DATE": f"{date} +0000", "GIT_COMMITTER_DATE": f"{date} +0000"}
    message = f"Join pull request {pull.number}\n".encode()
    return git.text("commit-tree", tree, "-p", before, "-p", pull.head, given=message, extra=NOBODY | dates)


def gather(git, github, places):
    """Args:
        git: repository to fetch into.
        github: the public pages.
        places: where everything lies.

    Returns:
        Everything the live state depends on.

    Raises:
        Unanswered: a fact is missing.
        RulesError: the owner's main holds no rules.
    """
    every = github.pulls(places.fork, "all")
    own = [pull for pull in every if pull.own and pull.base == places.main and pull.state != "merged"]
    main, away = fetch(git, places, own)
    base = Base(main, files(git, main), rules_of(git, main))
    look = Look(git, github, base, tuple(every))
    looked = [
        (pull, [], [away[pull]]) if pull in away else (pull, *look.at(pull))
        for pull in own
        if pull.state == "open"
    ]
    return Facts(main, tuple(looked))


def assemble(git, facts, apart):
    """Args:
        git: repository to build in.
        facts: everything the live state depends on.
        apart: why a pull request stays out although it passes, by its number and newest commit.

    Returns:
        The live state. The same facts give the same commit on every computer.
    """
    date = git.text("show", "--no-patch", "--format=%ct", facts.main)
    draft, joined, waiting = Draft(facts.main, files(git, facts.main)), [], []
    for pull, found, reasons in facts.looked:
        kept = reasons or apart.get((pull.number, pull.head), [])
        result = kept or join(git, draft, pull, found, date)
        if isinstance(result, Draft):
            draft = result
            joined.append(pull)
        else:
            waiting.append((pull, tuple(result) if isinstance(result, list) else (result,)))
    return State(facts.main, draft.commit, tuple(joined), tuple(waiting))


def build(git, github, places):
    """Args:
        git: repository to build in.
        github: the public pages.
        places: where everything lies.

    Returns:
        The live state of this moment.
    """
    return assemble(git, gather(git, github, places), {})
