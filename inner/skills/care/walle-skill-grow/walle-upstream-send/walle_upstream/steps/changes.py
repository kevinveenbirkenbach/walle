from .. import report, rules
from ..outside.guard import UNREAD
from ..words import is_older, is_own, pull_text
from .gates import AT_ONCE, BEFORE_SENDING, QUICK, is_held


def look(fork):
    """
    Args:
        fork: A fork whose copy is fresh.

    Returns:
        Branch, commit and pull request of every change the original has merged.
    """
    merged = []
    for branch in fork.changes():
        head, pull = fork.heads.get(branch), newest_pull(fork, branch)
        if pull is None:
            weigh(fork, branch, head)
        elif pull["state"] == "open":
            keep_up(fork, branch, head, pull)
        elif pull["merged_at"]:
            merged.append((branch, head if head else pull["head"]["sha"], pull))
        else:
            leave(fork, pull)
    return [*merged, *vanished(fork)]


def newest_pull(fork, branch):
    """
    Args:
        fork: The fork of the change.
        branch: Its branch.

    Returns:
        The pull request that counts for it, the open one first, None when it never had one. Somebody can also have
        opened one by hand, from the branch itself.
    """
    ask = fork.turn.github.pulls
    pulls = [pull for name in (rules.SENT + branch, branch) for pull in ask(fork.facts.original, fork.owner, name)]
    return next((pull for pull in pulls if pull["state"] == "open"), pulls[0] if pulls else None)


def leave(fork, pull):
    fork.memory["open"].pop(str(pull["number"]), None)
    fork.once(f"closed:{pull['html_url']}", report.CLOSED, title=pull["title"], link=pull["html_url"])


def vanished(fork):
    """
    Args:
        fork: A fork whose copy is fresh.

    Returns:
        Branch, commit and pull request of every merged change whose branches somebody deleted already.
    """
    gone = {number: branch for number, branch in fork.memory["open"].items() if branch not in fork.changes()}
    merged = []
    for number, branch in sorted(gone.items()):
        pull = fork.turn.github.pull(fork.facts.original, number)
        if pull["merged"]:
            merged.append((branch, pull["head"]["sha"], pull))
        elif pull["state"] == "closed":
            leave(fork, pull)
    return merged


def weigh(fork, branch, head):
    """
    Args:
        fork: The fork of the change.
        branch: A branch without a pull request.
        head: Its newest commit, None when only the branch of this program is left.
    """
    if head is None:
        sent = rules.SENT + branch
        fork.turn.quietly(fork.line(report.WOULD_DELETE, branch=sent), lambda: fork.clone.delete({sent: fork.heads[sent]}))
        return
    since = fork.calm(head, fork.turn.now)
    if since and fork.clone.commits(head, fork.merged) and not is_held(fork, branch, head, QUICK):
        fork.ready.append((since, branch, head))


def keep_up(fork, branch, head, pull):
    """
    Args:
        fork: The fork of the change.
        branch: Its branch.
        head: Its newest commit, None when only the branch of this program is left.
        pull: Its open pull request at the original, which shows what this program put there.
    """
    link, shown = pull["html_url"], pull["head"]["sha"]
    fork.waiting.append(link)
    fork.memory["open"][str(pull["number"])] = branch
    fork.once(f"open:{link}", report.OPENED, title=pull["title"], link=link)
    watch(fork, branch, pull)
    is_strange = is_older(pull, shown)
    is_renewed = head is not None and (head != shown or is_strange) and renew(fork, branch, head, pull)
    if is_strange and not (is_renewed and head == shown):
        fork.task(f"moved:{shown}", report.MOVED, title=pull["title"], link=link)


def watch(fork, branch, pull):
    """
    Args:
        fork: The fork of the change.
        branch: Its branch.
        pull: Its open pull request, which everybody can read already.
    """
    link, shown = pull["html_url"], pull["head"]["sha"]
    places = [*fork.private(rules.SENT + branch, shown), *fork.turn.guard.texts([pull["title"], pull["body"]])]
    if places:
        told = report.places(places)
        text = report.UNREAD_SENT if all(place.endswith(UNREAD) for place in places) else report.LEAKED
        fork.task(f"leaked:{shown}:{told}", text, title=pull["title"], places=told, link=link)
    files = ", ".join(rules.workflow_files(fork.clone.files(shown)))
    if files:
        fork.task(f"workflow:{shown}", report.WORKFLOW_SENT, title=pull["title"], files=files, link=link)


def renew(fork, branch, head, pull):
    """
    Args:
        fork: The fork of the change.
        branch: Its branch.
        head: Its newest commit, which the pull request does not show or does not describe yet.
        pull: Its open pull request.

    Returns:
        Whether the pull request holds that commit now.
    """
    if is_held(fork, branch, head, AT_ONCE):
        return False
    fields = judged(fork, branch, head, fork.turn.github.clock())
    if fields is None:
        return False
    line = fork.line(report.RETOLD, title=fields["title"], link=pull["html_url"])
    fork.turn.quietly(line, lambda: move(fork, branch, head, pull, fields))
    return True


def at_home(fork, branch, head, now):
    """
    Args:
        fork: The fork of the change.
        branch: Its branch.
        head: The commit that would be sent.
        now: What the clock of GitHub says at this question.

    Returns:
        Since when it runs at home without a fault, None when it does not do so long enough or the branch moved on.
    """
    since = fork.calm(head, now)
    return since if fork.clone.now_at(branch) == head else None


def judged(fork, branch, head, now):
    """
    Args:
        head: The commit that would be sent.
        now: What the clock of GitHub says at this question.

    Returns:
        The finished title and text, None when the change waits. Everything is asked here once more: the last look at
        the branch, its day at home and every step of gates.py. The second reader takes his time, so what is quick is
        asked again after him: the steps before him, the branch, the day at home and the switch of the owner. When the
        original took something out of its history meanwhile, he read another change than the one that would go.
    """
    if at_home(fork, branch, head, now) is None:
        return None
    if is_held(fork, branch, head, BEFORE_SENDING) or not fork.clone.only_grew() or is_held(fork, branch, head, QUICK):
        return None
    since, sentence = at_home(fork, branch, head, now), fork.sentences.get(head, "")
    if since is None or fork.turn.settings.stop.exists():
        return None
    if not sentence and not fork.turn.dry:
        return None
    fields = pull_text(fork.clone.commits(head, fork.merged), head, since, sentence)
    return None if is_told(fork, branch, head, fields) else fields


def move(fork, branch, head, pull, fields):
    if pull["head"]["sha"] != head:
        fork.clone.put(head, rules.SENT + branch)
    if is_own(pull):
        fork.turn.github.retext(fork.facts.original, pull["number"], fields)


def is_told(fork, branch, head, fields):
    """
    Args:
        fork: The fork of the change.
        branch: Its branch.
        head: The commit the text is about.
        fields: The finished title and text.

    Returns:
        Whether they hold something private, which is a task then.
    """
    places = report.places(fork.turn.guard.texts([*fields.values()]))
    if places:
        link = f"{fork.link}/tree/{branch}"
        fork.task(f"text:{branch}:{head}:{places}", report.UNFIT[rules.PRIVATE], branch=branch, places=places, link=link)
    return bool(places)


def send(fork, branch, head, now):
    """
    Args:
        fork: The fork of the change.
        branch: A branch that passed every rule.
        head: The commit that passed them.
        now: What the clock of GitHub says at this question.

    Returns:
        Whether it is open now, or would be in a real run.
    """
    fields = judged(fork, branch, head, now)
    if fields is None:
        return False
    if fork.turn.dry:
        fork.turn.count(f"{fork.slug}:{branch}", now)
        fork.say(report.WOULD_OPEN, title=fields["title"], link=f"{fork.link}/tree/{branch}")
        return True
    fork.clone.put(head, rules.SENT + branch)
    fields |= {"head": f"{fork.owner}:{rules.SENT}{branch}", "base": fork.facts.trunk}
    pull = fork.turn.github.open(fork.facts.original, fields)
    fork.memory["open"][str(pull["number"])] = branch
    fork.turn.count_opened([pull])
    fork.waiting.append(pull["html_url"])
    fork.once(f"open:{pull['html_url']}", report.OPENED, title=pull["title"], link=pull["html_url"])
    if pull["head"]["sha"] != head:
        fork.task(f"moved:{pull['head']['sha']}", report.MOVED, title=pull["title"], link=pull["html_url"])
    return True
