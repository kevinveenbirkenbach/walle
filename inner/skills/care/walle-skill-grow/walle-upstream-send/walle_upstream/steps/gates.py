from .. import report, rules
from ..outside.reader import GO, REPAIR, STOP


def nothing_private(fork, branch, head):
    places = fork.private(branch, head)
    return (rules.PRIVATE, {"places": report.places(places)}) if places else None


def no_workflow(fork, _, head):
    files = rules.workflow_files(fork.clone.files(head))
    return (rules.WORKFLOW, {"files": ", ".join(files)}) if files else None


def never_closed(fork, _, head):
    for pull in fork.closed:
        if fork.clone.repeats(head, pull["number"]):
            return rules.TURNED_DOWN, {"title": pull["title"]}
    return None


def all_green(fork, _, head):
    why = rules.BY_CHECKS[fork.turn.github.checks(fork.slug, head)]
    return (why, {}) if why else None


def read_by_another(fork, branch, head):
    """
    Args:
        fork: The fork of the change.
        branch: Its branch.
        head: Its newest commit.

    Returns:
        Why the change waits, nothing when a second reader let exactly this commit go. A dry run asks nobody.
    """
    if fork.turn.dry:
        return None
    link, purpose = f"{fork.link}/tree/{branch}", fork.clone.commits(head, fork.merged)[0][0]
    answer = fork.turn.reader.read(fork.clone, head, fork.name_of(branch), purpose)
    if answer.word == REPAIR:
        return rules.FAULTY, {"hints": report.hints(each for each in answer.findings if each["grade"] == STOP)}
    if answer.word != GO:
        return rules.UNREAD, {}
    fork.sentences[head] = answer.text
    if answer.findings:
        fork.once(f"hints:{branch}:{head}", report.HINTS, branch=branch, hints=report.hints(answer.findings), link=link)
    return None


AT_ONCE = (nothing_private, no_workflow)
QUICK = (*AT_ONCE, never_closed, all_green)
BEFORE_SENDING = (*QUICK, read_by_another)


def is_held(fork, branch, head, gates):
    """
    Args:
        fork: The fork of the change.
        branch: Its branch.
        head: Its newest commit.
        gates: What is asked, one after the other. Each gives nothing, or why the change waits and the words for it.

    Returns:
        Whether the change waits; what walle has to repair is a task afterwards.
    """
    for gate in gates:
        found = gate(fork, branch, head)
        if found:
            why, words = found
            if why in report.UNFIT:
                link = f"{fork.link}/tree/{branch}"
                key = f"{why}:{branch}:{head}:{' '.join(words.values())}"
                fork.task(key, report.UNFIT[why], branch=branch, link=link, **words)
            return True
    return False
