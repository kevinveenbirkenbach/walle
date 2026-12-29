from .. import report
from ..outside.clone import THEIRS
from ..rules import GREEN, NEWS, NONE, RED

SHORT = 12
NOTHING, REPAIRED = "", "-repaired"
TITLE = "News of the original"
TEXT = "The program walle-upstream-send opened this to have the news checked. It moves the main branch once GitHub Actions is green."


def follow(fork):
    """
    Args:
        fork: A fork whose copy is fresh.
    """
    waiting = [settle(fork, branch, head) for branch, head in sorted(fork.heads.items()) if branch.startswith(NEWS)]
    if any(waiting) or fork.clone.holds(fork.main, THEIRS):
        return
    theirs = fork.clone.known(THEIRS)
    propose(fork, fork.clone.merged(fork.main, theirs), NOTHING)


def propose(fork, candidate, ending):
    """
    Args:
        fork: The fork the news is for.
        candidate: A commit that holds its main branch and the news, None when they contradict each other.
        ending: What its branch is called besides the commit, nothing while only this program worked on it.
    """
    if candidate is None:
        original = fork.facts.original.split("/")[0]
        link = f"{fork.link}/compare/{fork.facts.main}...{original}:{fork.facts.trunk}"
        fork.task("conflict", report.CONFLICT, link=link)
        return
    fork.turn.quietly(fork.line(report.NEWS_TRIED), lambda: offer(fork, name_of(candidate) + ending, candidate))


def name_of(commit):
    return f"{NEWS}{commit[:SHORT]}"


def offer(fork, branch, candidate):
    fork.clone.push(candidate, branch)
    ask_for_checks(fork, branch)


def ask_for_checks(fork, branch):
    if fork.turn.github.pulls(fork.slug, fork.owner, branch):
        return
    fields = {"title": TITLE, "body": TEXT, "head": branch, "base": fork.facts.main}
    fork.turn.github.open(fork.slug, fields)


def settle(fork, branch, head):
    """
    Args:
        fork: The fork the news waits in.
        branch: The branch that holds the news.
        head: Its commit.

    Returns:
        Whether this news still waits for its checks or for walle.
    """
    clone = fork.clone
    if clone.holds(fork.main, head):
        forget(fork, branch, head)
        return False
    if not clone.holds(head, fork.main):
        return is_renewed(fork, branch, head)
    checks = fork.turn.github.checks(fork.slug, head)
    if branch == name_of(head) and checks != GREEN and not clone.holds(head, THEIRS):
        forget(fork, branch, head)
        return False
    if checks == GREEN:
        line = fork.line(report.NEWS_IN, link=f"{fork.link}/commits/{fork.facts.main}")
        fork.turn.act(line, lambda: move(fork, branch, head))
        return fork.turn.dry
    if checks == RED:
        fork.task(f"news-red:{head}", report.NEWS_RED, link=f"{fork.link}/tree/{branch}")
        return True
    if checks == NONE:
        fork.task(f"news-unchecked:{head}", report.NEWS_UNCHECKED, link=f"{fork.link}/tree/{branch}")
    fork.turn.quietly(fork.line(report.NEWS_TRIED), lambda: ask_for_checks(fork, branch))
    return True


def forget(fork, branch, head):
    fork.turn.quietly(fork.line(report.WOULD_DELETE, branch=branch), lambda: fork.clone.delete({branch: head}))


def is_renewed(fork, branch, head):
    """
    Args:
        fork: The fork the news waits in.
        branch: A branch of news the main branch has moved past.
        head: Its commit, which is dropped whatever its checks say.

    Returns:
        Whether it waits again already, because walle repaired something there. A branch only this program worked on
        is made anew from the news itself.
    """
    if branch == name_of(head):
        forget(fork, branch, head)
        return False
    candidate = fork.clone.merged(fork.main, head)
    propose(fork, candidate, REPAIRED)
    if candidate:
        forget(fork, branch, head)
    return True


def move(fork, branch, head):
    fork.clone.push(head, fork.facts.main)
    fork.heads[fork.facts.main] = head
    fork.clone.delete({branch: head})
