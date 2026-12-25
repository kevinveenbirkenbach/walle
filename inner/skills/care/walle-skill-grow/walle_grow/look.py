from dataclasses import dataclass

from walle_grow.changes import changes
from walle_grow.git import FOREIGN, GitError
from walle_grow.judge import OWNER, UNREADABLE, WALLE, Reason, check_reasons, judge
from walle_grow.pages import SKILL


def start_of(git, main, head):
    """Args:
        git: repository that holds both.
        main: newest commit of the owner's main.
        head: newest commit of a pull request.

    Returns:
        The commit both come from, or "" when there is not exactly one.
    """
    try:
        starts = git.text("merge-base", "--all", main, head, limit=FOREIGN).splitlines()
    except GitError:
        return ""
    return starts[0] if len(starts) == 1 else ""


@dataclass(frozen=True)
class Look:
    """Args:
        git: repository that holds the commits.
        github: the public pages.
        base: what the owner has.
        every: every pull request there ever was.
    """

    git: object
    github: object
    base: object
    every: tuple

    def changes(self, pull):
        """Args:
            pull: a pull request.

        Returns:
            Every file it changes, or None when it does not start from the owner's main.
        """
        start = start_of(self.git, self.base.main, pull.head)
        return changes(self.git, start, pull.head) if start else None

    def at(self, pull):
        """Args:
            pull: an open pull request.

        Returns:
            Why it waits, and every file it changes when it does not.
        """
        if pull.draft:
            return [], [Reason(WALLE, "It is still marked as a draft.")]
        try:
            found = self.changes(pull)
            if found is None:
                return [], [Reason(WALLE, "It does not start from your main.")]
            reasons = judge(self.git, self.base, pull.head, found)
        except GitError:
            return [], [Reason(WALLE, UNREADABLE)]
        reasons = reasons or check_reasons(self.github.runs(pull.head), self.base.rules)
        reasons = reasons or self.shared(pull) or self.repeated(pull, found)
        return [] if reasons else found, reasons

    def shared(self, pull):
        """Args:
            pull: an open pull request.

        Returns:
            Why the same commit in a pull request to another branch keeps it waiting.
        """
        if any(other.head == pull.head and other.base != pull.base for other in self.every):
            text = "Another pull request has the same newest commit, so nobody can tell their checks apart."
            return [Reason(WALLE, f"{text} A new commit helps.")]
        return []

    def repeated(self, pull, found):
        """Args:
            pull: an open pull request.
            found: every file it changes.

        Returns:
            Why a closed one with the same change keeps it waiting.
        """
        closed = [other for other in self.every if other.own and other.state == "closed" and other.base == pull.base]
        same = [other.number for other in closed if self.is_refused(other, found)]
        return [Reason(OWNER, f"You closed the same before, as pull request {same[0]}.")] if same else []

    def is_refused(self, other, found):
        """Args:
            other: a closed pull request.
            found: every file an open one changes.

        Returns:
            Whether both leave the same files, or both bring the same new page of a skill, which the owner still does
            not have. One that nobody can read any more says nothing.
        """
        try:
            before = self.changes(other) or ()
        except GitError:
            return False
        pages, again = ({each.path for each in one if each.path.endswith(f"/{SKILL}")} for one in (before, found))
        same = {(each.path, each.new) for each in before} == {(each.path, each.new) for each in found}
        return same or not (pages & again) <= self.base.known.keys()
