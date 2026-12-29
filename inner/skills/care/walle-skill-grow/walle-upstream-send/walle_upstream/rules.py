from dataclasses import dataclass
from datetime import datetime, timedelta

from .record import DAMAGED, END, FAULT, SEEN, START

DONE = "success"
BEARABLE = {DONE, "skipped", "neutral"}
GREEN, RED, PENDING, NONE = "GREEN", "RED", "PENDING", "NONE"

DAY_AT_HOME = timedelta(hours=24)
DAY_OF_THE_LIMIT = timedelta(hours=23)
OPENED_PER_DAY = 5
HOME = "home"
NEWS, SENT = "upstream-news/", "upstream-send/"
WORKFLOWS = (".github/workflows/", ".github/actions/")
WAITING = "waiting"
UNCHECKED, FAILED, WORKFLOW, PRIVATE, TURNED_DOWN = "unchecked", "failed", "workflow", "private", "turned down"
UNREAD, FAULTY = "unread", "faulty"
BY_CHECKS = {GREEN: None, RED: FAILED, PENDING: WAITING, NONE: UNCHECKED}


@dataclass(frozen=True)
class Event:
    is_fault: bool
    time: datetime
    fork: str
    commit: str


@dataclass(frozen=True)
class Stay:
    since: datetime
    faults: tuple


def is_change(branch, main):
    return branch not in (main, HOME) and not branch.startswith((NEWS, SENT))


def latest_moments(lines, now):
    """
    Args:
        lines: The list of deploys and faults in the order it was written.
        now: The time of the question.

    Returns:
        Until when each line can have happened: its own time while that fits to the lines before it and to now,
        else the time of the next line that does.
    """
    fits, highest = [], None
    for line in lines:
        time = line["time"]
        fits.append(time is not None and time <= now and (highest is None or highest <= time))
        highest = time if fits[-1] else highest
    moments, latest = [], now
    for line, is_fit in zip(reversed(lines), reversed(fits), strict=True):
        latest = line["time"] if is_fit else latest
        moments.append(latest)
    return [*reversed(moments)]


def is_loose(lines, now):
    """
    Args:
        lines: The list of deploys and faults in the order it was written.
        now: The time of the question.

    Returns:
        Whether nobody can say yet until when the last thing in it happened.
    """
    return bool(lines) and (lines[-1]["what"] == START or latest_moments(lines, now)[-1] != lines[-1]["time"])


def is_trouble(line):
    return line["what"] in (FAULT, DAMAGED) or (line["what"] == END and not line["green"])


def events(lines, role, now):
    """
    Args:
        lines: The list of deploys and faults in the order it was written.
        role: The role that is asked for.
        now: The time of the question.

    Returns:
        What happened to that role, the oldest first. A deploy that never ended is a fault until the line after it,
        and a damaged line is a fault of every role.
    """
    moments = [*latest_moments(lines, now), now]
    ended = {line["deploy"] for line in lines if line["what"] == END}
    found = []
    for number, line in enumerate(lines):
        if line["what"] == SEEN or ("role" in line and line["role"] != role):
            continue
        if line["what"] == START:
            if line["deploy"] not in ended:
                found.append(Event(True, moments[number + 1], line["fork"], line["commit"]))
        elif is_trouble(line):
            found.append(Event(True, moments[number], "", ""))
        else:
            found.append(Event(False, moments[number], line["fork"], line["commit"]))
    return found


def stay(happened, holds):
    """
    Args:
        happened: The deploys and faults of a role, the oldest first.
        holds: Says whether such a deploy held the change.

    Returns:
        Since when the change runs at home without a gap and the faults since then, None when it does not run.
    """
    since, faults, later = None, (), []
    for event in reversed(happened):
        if event.is_fault:
            later.append(event.time)
        elif not holds(event):
            break
        else:
            since, faults = event.time, tuple(later)
    return None if since is None else Stay(since, faults)


def calm_since(at_home, now):
    """
    Args:
        at_home: The stay of a change at home, None when it does not run there.
        now: The time of the question.

    Returns:
        Since when it runs without a fault, None while its day is still to come or not over yet.
    """
    if at_home is None:
        return None
    since = max((at_home.since, *at_home.faults))
    return since if now - since >= DAY_AT_HOME else None


def verdict(workflows, checks, statuses):
    """
    Args:
        workflows: The runs of GitHub Actions on one commit.
        checks: The check runs of the same commit, also those of other apps.
        statuses: The statuses other apps gave the same commit.

    Returns:
        GREEN, RED, PENDING, or NONE when GitHub Actions did not run or left a workflow out.
    """
    ended = [each["conclusion"] for each in (*workflows, *checks) if each["status"] == "completed"]
    ended += [each["state"] for each in statuses if each["state"] != "pending"]
    if not BEARABLE.issuperset(ended):
        return RED
    if len(ended) < len(workflows) + len(checks) + len(statuses):
        return PENDING
    return GREEN if {each["conclusion"] for each in workflows} == {DONE} else NONE


def workflow_files(files):
    return [file for file in files if file.startswith(WORKFLOWS)]


def lately(times, now):
    """
    Args:
        times: When pull requests were opened, by the clock of GitHub.
        now: What that clock says now.

    Returns:
        How many of them count for the limit of a day.
    """
    return sum(now - time < DAY_OF_THE_LIMIT for time in times)


def next_one(ready, opened):
    """
    Args:
        ready: Role, start of the calm time and branch of every change that may go.
        opened: How many pull requests count for the limit of a day.

    Returns:
        The one that ran at home the longest, None when nothing may go now.
    """
    if opened >= OPENED_PER_DAY:
        return None
    return min(ready, key=lambda each: (each[1], each[0], each[2]), default=None)
