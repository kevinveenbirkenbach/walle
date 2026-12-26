import math
import tempfile
import time
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from walle_grow.changes import files
from walle_grow.git import GitError, TooLarge, Unanswered
from walle_grow.github import own_of
from walle_grow.judge import GITHUB, OWNER, UNREADABLE, WALLE, Base, Reason
from walle_grow.look import TRIES, Look, name_of, refusals, undone
from walle_grow.pages import SKILL, strays
from walle_grow.rules import rules_of

OWNERS = "refs/owner/main"
LARGE = "refs/large"
LARGEST_STORE = 1024 * 1024 * 1024
GREEN_SECONDS = 21600
TOO_NEW = "GitHub has not sent its newest commit yet. That comes by itself."
FULL = "walle's pull requests fill the space they may take. make grow-off and then make grow-on empties it."
NOBODY = {
    "GIT_AUTHOR_NAME": "walle-skill-grow",
    "GIT_AUTHOR_EMAIL": "walle-skill-grow@localhost",
    "GIT_COMMITTER_NAME": "walle-skill-grow",
    "GIT_COMMITTER_EMAIL": "walle-skill-grow@localhost",
}


class Full(GitError):
    pass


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
class Past:
    """Args:
        green: pull requests whose checks were green, with what Look keeps of them. What is found green is written into it at
            once, so that a look that breaks off has not asked in vain.
        live: commit he has of a pull request, by its number.
        grown: number and commit of each pull request he ever had.
    """

    green: dict
    live: dict
    grown: tuple

    def forget(self, own):
        """Args:
            own: walle's pull requests as GitHub names them.

        Returns:
            Nothing. What was green counts for six hours, because somebody may let the checks run again, and only as
            long as anybody may ask for it.
        """
        asked = {name_of(*pair) for pair in [*((pull.number, pull.head) for pull in own), *self.live.items()]}
        for name in [*self.green]:
            if name not in asked or not 0 <= time.time() - self.green[name]["at"] <= GREEN_SECONDS:
                del self.green[name]


@dataclass(frozen=True)
class Facts:
    """Args:
        main: newest commit of the owner's main.
        own: walle's pull requests to it as GitHub names them.
        looked: each open pull request with the files it changes when it may join, and why it waits when not.
        stays: each one he has, at the commit he has, that still passes or waits only for an answer of GitHub, with the
            files it changes and why it waits, or that the owner merged.
        unread: numbers of the closed ones nobody can read, so that nobody can tell when something of them comes back.
        gone: numbers of those the owner merged and undid.
        back: why a pull request brings back something of a closed one, by its number and commit, as far as only the Pi
            can tell, which knows what he had.
    """

    main: str
    own: tuple
    looked: tuple
    stays: tuple
    unread: tuple
    gone: frozenset
    back: dict


@dataclass(frozen=True)
class Wish:
    """Args:
        there: name in the repository of somebody else.
        here: name for it in this one.
        commit: the commit it stands for.
    """

    there: str
    here: str
    commit: str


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
        The newest commit of the owner's main, the closed ones that are here, and why nobody can look at a pull request,
        for each one that is not. A closed one counts with the commit git shows for it.

    Raises:
        GitError: a closed one is shown but not here, so nobody knows what the owner refused.
    """
    git.tidy()
    address = places.address(places.owner)
    shown = git.heads(address, "refs/pull/*/head")
    closed = [replace(pull, head=shown[ref_of(pull)]) for pull in pulls if pull.state == "closed" and ref_of(pull) in shown]
    wanted = [*closed, *(pull for pull in pulls if pull.state == "open")]
    git.fetch(address, {f"refs/heads/{places.main}": OWNERS})
    for old in git.refs("refs/pull").keys() - {here_of(pull) for pull in wanted}:
        git.raw("update-ref", "-d", old)  # nocheck: clean.inline-sql -- a git subcommand, not an SQL statement
    away = missing(git, address, wanted)
    return git.text("rev-parse", OWNERS), [pull for pull in closed if pull not in away], away


def missing(git, address, pulls):
    """Args:
        git: repository to fetch into; the owner's main is in it.
        address: repository to read from.
        pulls: pull requests, the closed ones first.

    Returns:
        Why nobody can look at a pull request, for each one whose commit is not here in the end.

    Raises:
        GitError: a closed one is not here, so nobody knows what the owner refused.
        Full: the same, and it does not come by itself.
    """
    there, away = git.refs("refs/pull"), {}
    for pull in pulls:
        is_here = there.get(here_of(pull)) == pull.head
        reason = None if is_here else bring(git, address, Wish(ref_of(pull), here_of(pull), pull.head))
        if reason:
            away[pull] = reason
        if reason and pull.state == "closed" and reason.text != UNREADABLE:
            raise Full(FULL) if reason.text == FULL else GitError(f"pull request {pull.number}, which was closed, is not here")
    return away


def ref_of(pull):
    """Args:
        pull: a pull request.

    Returns:
        Where the owner's repository shows its newest commit.
    """
    return f"refs/pull/{pull.number}/head"


def here_of(pull):
    """Args:
        pull: a pull request.

    Returns:
        Where this repository keeps its newest commit.
    """
    return f"refs/pull/{pull.number}"


def bring(git, address, wish):
    """Args:
        git: repository to fetch into; the owner's main is in it.
        address: repository to read from.
        wish: what is not here yet.

    Returns:
        Why it does not come, or None. What was too large three times is not asked for again.
    """
    marks = git.refs(f"{LARGE}/{wish.commit}")
    if len(marks) >= TRIES:
        return Reason(WALLE, UNREADABLE)
    if git.weight() > LARGEST_STORE:
        return Reason(OWNER, FULL)
    try:
        git.fetch(address, {wish.there: wish.here})
    except TooLarge:
        git.raw("update-ref", f"{LARGE}/{wish.commit}/{len(marks)}", OWNERS)  # nocheck: clean.inline-sql -- a git subcommand, not an SQL statement
        return Reason(GITHUB, TOO_NEW)
    except Unanswered:
        return Reason(GITHUB, TOO_NEW)
    return None if git.named(wish.here) == wish.commit else Reason(GITHUB, TOO_NEW)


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
        git.raw("update-index", "-z", "--index-info", given="".join(f"{line}\0" for line in lines).encode(), extra=index)  # nocheck: clean.inline-sql -- a git subcommand, not an SQL statement
        tree = git.text("write-tree", extra=index)
    dates = {"GIT_AUTHOR_DATE": f"{date} +0000", "GIT_COMMITTER_DATE": f"{date} +0000"}
    message = f"Join pull request {pull.number}\n".encode()
    return git.text("commit-tree", tree, "-p", before, "-p", pull.head, given=message, extra=NOBODY | dates)


def earlier(git, every, grown):
    """Args:
        git: repository that holds the commits.
        every: every pull request there ever was.
        grown: number and commit of each pull request he ever had.

    Returns:
        Each one of walle that was closed, at each commit he had of it, as far as it is still here.
    """
    no = {pull.number: pull for pull in every if pull.own and pull.state == "closed"}
    return [replace(no[number], head=head) for number, head in grown if number in no and git.named(f"{head}^{{commit}}")]


def returns(git, look, pairs, past):
    """Args:
        git: repository that holds the commits.
        look: what looked at the open pull requests.
        pairs: pull requests that pass, with every file they change.
        past: what is known from before.

    Returns:
        Why one of them brings back something of a closed one, by its number and commit: what he had of it before it was
        changed and then closed, or, in one he never had, what a later one was closed for.
    """
    had = {*past.live.items(), *map(tuple, past.grown)}
    again = replace(look, closed=refusals(git, look.base.main, earlier(git, look.every, past.grown))[0])
    found = {}
    for pull, what in pairs:
        name = (pull.number, pull.head)
        found[name] = again.repeated(what, pull.number) or ([] if name in had else look.repeated(what, math.inf))
    return {name: why for name, why in found.items() if why}


def gather(git, github, places, past, every):
    """Args:
        git: repository to fetch into.
        github: the public pages.
        places: where everything lies.
        past: what is known from before.
        every: every pull request the owner's repository ever had.

    Returns:
        Everything the live state depends on.

    Raises:
        GitError: git broke off, so a fact is missing.
        Unanswered: a fact is missing.
        RulesError: the owner's main holds no rules.
    """
    own = own_of(every, places)
    main, closed, away = fetch(git, places, own)
    past.forget(own)
    base = Base(main, files(git, main), rules_of(git, main))
    refused, readable = refusals(git, main, closed)
    taken_back = undone(git, base.known, own)
    look = Look(git, github, base, tuple(every), refused + taken_back, past.green)
    looked = look.over(own, away)
    gone = frozenset(pull.number for pull, _ in taken_back)
    stays = look.staying([replace(pull, head=past.live[pull.number]) for pull in own if pull.number in past.live.keys() - gone])
    back = returns(git, look, [*(row[:2] for row in looked if not row[2]), *(row[:2] for row in stays)], past)
    unread = tuple(pull.number for pull in own if pull.state == "closed" and pull.number not in readable)
    return Facts(main, own, looked, stays, unread, gone, back)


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
    return assemble(git, gather(git, github, places, Past({}, {}, ()), github.pulls()), {})
