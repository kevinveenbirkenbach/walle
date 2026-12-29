from .. import inventory, report
from ..outside.clone import ORIGINAL_TAGS
from ..outside.github import SITE
from ..rules import SENT


def finish(fork, merged):
    """
    Args:
        fork: A fork whose copy is fresh.
        merged: Branch, commit and pull request of every change that counts as merged.
    """
    if merged or (fork.home and fork.memory["done"]):
        tidy(fork, merged, usable_release(fork))


def usable_release(fork):
    """
    Args:
        fork: A fork whose copy is fresh.

    Returns:
        The newest release of the original, None when there is none this run can use.
    """
    tag = fork.turn.github.release(fork.facts.original)
    if tag is None:
        return None
    if not inventory.is_safe(tag):
        fork.task(f"tag:{tag}", report.ODD_RELEASE, tag=tag, link=f"{SITE}{fork.facts.original}/releases")
        return None
    return tag if fork.clone.known(ORIGINAL_TAGS + tag) else None


def tidy(fork, merged, tag):
    done = [(branch, head, pull) for branch, head, pull in merged if is_released(fork, branch, head, pull, tag)]
    fork.memory["done"] |= {head: commit_at_original(fork, pull) for _, head, pull in done}
    if tag:
        put_back(fork, tag)
    for branch, head, pull in done:
        left = {name: fork.heads[name] for name in (branch, SENT + branch) if name in fork.heads}
        if left:
            drop(fork, left, pull)
        fork.memory["open"].pop(str(pull["number"]), None)


def drop(fork, branches, pull):
    line = fork.line(report.DELETED, title=pull["title"], branch=min(branches, key=len), link=pull["html_url"])
    fork.turn.act(line, lambda: fork.clone.delete(branches))


def is_released(fork, branch, head, pull, tag):
    """
    Args:
        fork: The fork of the change.
        branch: Its branch.
        head: The newest commit of its branch.
        pull: Its pull request as the list showed it.
        tag: The newest release of the original, None without a usable one.

    Returns:
        Whether GitHub says once more that it is merged, and that release holds it.
    """
    words = {"title": pull["title"], "link": pull["html_url"]}
    fresh = fork.turn.github.pull(fork.facts.original, pull["number"])
    if not fresh["merged"]:
        return False
    if not has_all(fork, fresh["head"]["sha"], [head, *(fork.heads[name] for name in [SENT + branch] if name in fork.heads)]):
        fork.task(f"late:{head}", report.LATE, **words)
        return False
    commit = fresh["merge_commit_sha"]
    if tag and fork.clone.known(commit) and fork.clone.holds(ORIGINAL_TAGS + tag, commit):
        return True
    fork.once(f"merged:{pull['html_url']}", report.MERGED, **words)
    return False


def has_all(fork, sent, heads):
    """
    Args:
        fork: The fork of a merged change.
        sent: The commit the original has merged.
        heads: The newest commits of its branches.

    Returns:
        Whether nothing on them came later.
    """
    return bool(fork.clone.known(sent)) and all(fork.clone.holds(sent, head) for head in heads)


def commit_at_original(fork, pull):
    return fork.turn.github.pull(fork.facts.original, pull["number"])["merge_commit_sha"]


def put_back(fork, tag):
    """
    Args:
        fork: A fork with changes a release holds.
        tag: The newest release of the original.
    """
    release = ORIGINAL_TAGS + tag
    held = [head for head, commit in fork.memory["done"].items() if fork.clone.has_both(head, commit, release)]
    if not fork.home or not held or fork.clone.loses(fork.home, [release, *held]):
        return
    url = SITE + fork.facts.original + (".git" if fork.entry.url.endswith(".git") else "")
    line = fork.line(report.BACK, tag=tag, link=f"{SITE}{fork.facts.original}/releases/tag/{tag}")
    fork.turn.act(line, lambda: inventory.point_to(fork.entry, url, tag))
    fork.home = None
