import time
from dataclasses import dataclass
from functools import partial
from itertools import takewhile
from pathlib import PurePosixPath

from walle_grow.changes import changes
from walle_grow.git import FOREIGN, GitError, Limit, SaidNo, TooMuch
from walle_grow.judge import (
    GITHUB,
    OWNER,
    UNREADABLE,
    WALLE,
    Reason,
    check_reasons,
    judge,
    numbers,
)
from walle_grow.pages import SKILL

CUT = "refs/cut"
CONFLICT = Reason(WALLE, "It does not fit your main any more. It has to be brought up to date.")
UNDECIDED = Reason(GITHUB, "GitHub has not said yet whether it fits your main.")
TRIES = 3
CLOSED = Limit(120, 8 * 1024 * 1024)


def starts_of(git, main, head):
    """Args:
        git: repository that holds both.
        main: newest commit of the owner's main.
        head: newest commit of a pull request.

    Returns:
        The commits both come from. A pull request can live only when there is exactly one.
    """
    try:
        return git.text("merge-base", "--all", main, head, limit=FOREIGN).splitlines()  # nocheck: clean.inline-sql -- a git subcommand, not an SQL statement
    except SaidNo:
        return []


def changes_of(git, main, head):
    """Args:
        git: repository that holds both.
        main: newest commit of the owner's main.
        head: newest commit of a pull request.

    Returns:
        Every file it changes, or None when it does not start from the owner's main.
    """
    starts = starts_of(git, main, head)
    return changes(git, starts[0], head, FOREIGN) if len(starts) == 1 else None


def brought_by(git, main, head):
    """Args:
        git: repository that holds both.
        main: newest commit of the owner's main.
        head: newest commit of a pull request that the owner closed.

    Returns:
        Every file it changes. When it starts from nothing the owner has, only what they do not have, or None when that is
        nothing, because then nobody can say what it wanted.
    """
    starts = starts_of(git, main, head)
    if starts:
        return changes(git, starts[0], head, CLOSED)
    return [each for each in changes(git, main, head, CLOSED) if each.old is None] or None


def read(git, head, ask):
    """Args:
        git: repository that holds the commit.
        head: newest commit of a pull request.
        ask: what to find out about it.

    Returns:
        The answer, or None when nobody can read it.

    Raises:
        GitError: git broke off, so there is no answer. After three times in a row the fault lies in the commit, for as
            long as it goes on.
    """
    marks = git.refs(f"{CUT}/{head}")
    try:
        answer = ask()
    except TooMuch:
        return None
    except GitError:
        if len(marks) >= TRIES:
            return None
        git.raw("update-ref", f"{CUT}/{head}/{len(marks)}", head)  # nocheck: clean.inline-sql -- a git subcommand, not an SQL statement
        raise
    for mark in marks:
        git.raw("update-ref", "-d", mark)  # nocheck: clean.inline-sql -- a git subcommand, not an SQL statement
    return answer


def refusals(git, main, closed):
    """Args:
        git: repository that holds them.
        main: newest commit of the owner's main.
        closed: pull requests of walle that the owner closed.

    Returns:
        Each that brought something, with what it brought, and the numbers of all that somebody can read.
    """
    found = [(pull, read(git, pull.head, partial(brought_by, git, main, pull.head))) for pull in closed]
    return tuple(pair for pair in found if pair[1]), {pull.number for pull, what in found if what is not None}


def undone(git, known, pulls):
    """Args:
        git: repository that holds the owner's main.
        known: every file of it.
        pulls: pull requests of walle.

    Returns:
        Each that the owner merged and took back, with what it had brought.
    """
    merges = [pull for pull in pulls if pull.merge and git.named(f"{pull.merge}^1")]
    found = [(pull, read(git, pull.merge, partial(changes, git, f"{pull.merge}^1", pull.merge, CLOSED))) for pull in merges]
    return tuple((pull, what) for pull, what in found if what and is_gone(known, what))


def name_of(number, head):
    """Args:
        number: number of a pull request.
        head: a commit of it.

    Returns:
        The name under which its green checks are remembered. They count for no other pull request with the same commit.
    """
    return f"{number} {head}"


def is_gone(known, what):
    """Args:
        known: every file of the owner's main.
        what: every file a merged pull request changed.

    Returns:
        Whether the owner took it back: all files it brought are gone, or, when it brought none, all it changed are as
        they were before.
    """
    fresh = [each for each in what if each.old is None]
    return all(known.get(each.path) == each.old for each in fresh or what)


def names(paths):
    """Args:
        paths: files.

    Returns:
        The names of the skills whose page is among them.
    """
    return {PurePosixPath(path).parent.name for path in paths if PurePosixPath(path).name == SKILL}


@dataclass(frozen=True)
class Look:
    """Args:
        git: repository that holds the commits.
        github: the public pages.
        base: what the owner has.
        every: every pull request there ever was.
        closed: each one of walle that the owner closed or undid, with every file it changes.
        green: pull requests whose checks were green before, by name_of, with the workflows that were asked for, the
            numbers of the runs, when that was and the owner's main it could be merged with.
    """

    git: object
    github: object
    base: object
    every: tuple
    closed: tuple
    green: dict

    def at(self, pull):
        """Args:
            pull: an open pull request.

        Returns:
            Every file it changes, none when nobody looked that far, and why it waits.
        """
        if pull.draft:
            return [], [Reason(WALLE, "It is still marked as a draft.")]
        answer = read(self.git, pull.head, lambda: self.judged(pull))
        if answer is None:
            return [], [Reason(WALLE, UNREADABLE)]
        found, reasons = answer
        reasons = reasons or self.repeated(found, pull.number) or self.checks(pull)
        return found, reasons

    def over(self, own, away):
        """Args:
            own: walle's pull requests.
            away: why nobody can look at one of them, for each whose commit is not here.

        Returns:
            Each open one with the files it changes when it may join, and why it waits when not.
        """
        still = [pull for pull in own if pull.state == "open"]
        rows = [(pull, [], [away[pull]]) if pull in away else (pull, *self.at(pull)) for pull in still]
        return tuple((pull, [] if reasons else what, reasons) for pull, what, reasons in rows)

    def staying(self, had):
        """Args:
            had: pull requests he has, each at the commit he has.

        Returns:
            Those that are open and pass or wait only for an answer of GitHub, with the files they change and why they
            wait, and those the owner merged.
        """
        here = [pull for pull in had if pull.state != "closed" and self.git.named(f"{pull.head}^{{commit}}")]
        found = [(pull, *self.at(pull)) if pull.state == "open" else (pull, [], []) for pull in here]
        return tuple(row for row in found if all(reason.who == GITHUB for reason in row[2]))

    def judged(self, pull):
        """Args:
            pull: an open pull request.

        Returns:
            Every file it changes, and why it waits whatever GitHub says about it.
        """
        found = changes_of(self.git, self.base.main, pull.head)
        if found is None:
            return [], [Reason(WALLE, "It does not start from your main.")]
        reasons = judge(self.git, self.base, pull.head, found)
        return found, reasons or self.shared(pull)

    def checks(self, pull):
        """Args:
            pull: a pull request.

        Returns:
            Why its checks keep it waiting. What was green a while ago is not asked again, and whether it can be merged only
            when the owner's main is another one. GitHub runs no checks for what it cannot merge, so the old ones count for
            nothing then.
        """
        workflows = self.base.rules.workflows
        name = name_of(pull.number, pull.head)
        known = self.green.get(name)
        if known is None or not set(workflows) <= set(known["workflows"]):
            runs = self.github.runs(pull)
            reasons = check_reasons(runs, self.base.rules)
            if reasons:
                return reasons if runs else self.unmerged(pull) or reasons
            known = {"workflows": list(workflows), "runs": numbers(runs), "at": time.time(), "main": ""}
        if known["main"] != self.base.main and pull in self.every:
            reasons = self.unmerged(pull)
            if reasons:
                return reasons
            known |= {"main": self.base.main}
        self.green[name] = known
        return []

    def unmerged(self, pull):
        """Args:
            pull: a pull request.

        Returns:
            Why GitHub does not call it mergeable. It says that only of the newest commit.
        """
        can_merge = self.github.can_merge(pull) if pull in self.every else True
        if can_merge is None:
            return [UNDECIDED]
        return [] if can_merge else [CONFLICT]

    def shared(self, pull):
        """Args:
            pull: an open pull request.

        Returns:
            Why the same commit of walle in a pull request to another branch keeps it waiting.
        """
        if any(other.own and other.head == pull.head and other.base != pull.base for other in self.every):
            text = "Another pull request has the same newest commit, so nobody can tell their checks apart."
            return [Reason(WALLE, f"{text} A new commit helps.")]
        return []

    def repeated(self, found, number):
        """Args:
            found: every file a pull request changes.
            number: its number. Of a closed one with a higher number only the same files count, because somebody may close
                the later one of two and keep the first. Whether walle had the first by then only the Pi knows.

        Returns:
            Why one that the owner closed keeps it waiting.
        """
        same = [other.number for other, before in self.closed if self.is_refused(other, before, found, number)]
        return [Reason(OWNER, f"It brings back something of pull request {same[0]}, which you closed or undid.")] if same else []

    def is_refused(self, other, before, found, number):
        """Args:
            other: a pull request that the owner closed or undid.
            before: every file it changes, at least one.
            found: every file an open one changes.
            number: the number of the open one.

        Returns:
            Whether the open one holds all of the closed one, or is later and brings a skill of the same name or touches a
            file of it, while the owner's main has not changed there since.
        """
        if {(each.path, each.new) for each in before} <= {(each.path, each.new) for each in found}:
            return True
        return other.number < number and (self.touches(other, before, found) or self.renews(before, found))

    def touches(self, other, before, found):
        """Args:
            other: a pull request that the owner closed or undid.
            before: every file it changes.
            found: every file an open one changes.

        Returns:
            Whether both change a file that is on the owner's main neither what the closed one wanted nor new since then.
        """
        again, known = {each.path for each in found}, self.base.known
        both = [each for each in before if each.path in again and known.get(each.path) != each.new]
        return any(not self.is_newer(each, other) for each in both)

    def is_newer(self, change, other):
        """Args:
            change: what a pull request does with one file.
            other: that pull request, which the owner closed or undid.

        Returns:
            Whether the owner's main changed there after it. Taking back a merge is the no itself, so when the file is as it
            was before the merge, only another change after that counts, and only after the last time it was merged.
        """
        place = ("--", f":(literal){change.path}")
        if other.merge and self.base.known.get(change.path) == change.old:
            shape = ("-m", "--first-parent", "--no-renames", "--raw", "--no-abbrev", "--format=")
            rows = self.git.text("log", *shape, f"{other.merge}..{self.base.main}", *place).splitlines()
            before, brought = (each.blob if each else "0" * 40 for each in (change.old, change.new))
            after = list(takewhile(lambda blob: blob != brought, (row.split()[3] for row in rows)))
            return before in after[1:]
        last = self.git.text("log", "-1", "--first-parent", "--format=%ct", self.base.main, *place)
        return last != "" and int(last) > other.closed

    def renews(self, before, found):
        """Args:
            before: every file a closed pull request changes.
            found: every file an open one changes.

        Returns:
            Whether both bring a skill of the same name that the owner does not have.
        """
        closed, again = (names(each.path for each in one if each.new) for one in (before, found))
        return bool(closed & again - names(self.base.known))
