import os
import stat
from dataclasses import dataclass

import clock
import clones
import entries
import mounts

TMP_AGE = 3 * clock.DAY
NO_CONTAINERS = "docker does not say which folders its containers use"
NO_READERS = "not every clone says which others it reads from"


@dataclass
class Around:
    now: float
    doubt: float | None
    containers: set | None
    borrowed: list
    unread: list
    troubles: set


def look_around(now, doubt, folders):
    """Args:
        now: the time this run goes by.
        doubt: when the clock was in doubt, or None.
        folders: where clones may lie.

    Returns:
        What is asked once and matters for every entry.
    """
    troubles = set()
    containers = None
    try:
        containers = mounts.container_folders()
    except mounts.Silent:
        troubles.add(NO_CONTAINERS)
    borrowed, unread = clones.borrowed(folders)
    return Around(now, doubt, containers, borrowed, unread, troubles | set(unread))


def occupied(tree):
    if any(info.st_uid != tree.stamps["."].st_uid for info in tree.infos):
        return "holds files of another user"
    if any(stat.S_ISSOCK(info.st_mode) for info in tree.infos):
        return "is or holds a socket"
    return "in use by a process" if entries.in_use(tree) else None


def needed_outside(tree, around):
    if around.containers is None:
        return NO_CONTAINERS
    if any(entries.below(os.path.realpath(folder), tree.real) for folder in around.containers):
        return "a container uses it"
    users = [name for name, lent in around.borrowed if entries.below(lent, tree.real) and not entries.below(name, tree.real)]
    if users:
        return f"another clone reads from it: {entries.plain(users[0])}"
    return NO_READERS if around.unread and stat.S_ISDIR(tree.stamps["."].st_mode) else None


def needed_now(tree, around):
    """Args:
        tree: what `entries.look` found in a clone nobody has open work in.
        around: the Around of this run.

    Returns:
        What needs the clone all the same, or None.
    """
    if entries.in_use(tree):
        return "in use by a process"
    return mounts.mounted(tree.real) or needed_outside(tree, around)


def describe(repo, state):
    numbers = f"dirty={state.dirty} unpushed={state.unpushed} stash={state.stash} remotes={state.remotes}"
    return ", ".join([f"clone {entries.plain(repo)}: {numbers}", *state.notes])


def open_clone(tree):
    return next((describe(name, state) for name, state in clones.states(tree) if state.open_work), None)


def keep_reason(tree, around):
    """Args:
        tree: what `entries.look` found.
        around: the Around of this run.

    Returns:
        Why the entry stays, or None.
    """
    age = around.now - tree.newest
    if age < TMP_AGE:
        return f"changed {age / clock.DAY:.1f}d ago, under 3d"
    reason = occupied(tree) or needed_outside(tree, around) or clones.other_tool(tree) or open_clone(tree)
    if reason is None and around.doubt is not None and around.now - around.doubt < TMP_AGE:
        return "this machine started or its clock jumped, so no age is sure for 3d"
    return reason


def unreadable(around, error):
    """Args:
        around: the Around of this run, which remembers every trouble once.
        error: why an entry could not be checked.

    Returns:
        The reason why the entry stays.
    """
    if isinstance(error, FileNotFoundError):
        return "changed while it was checked"
    around.troubles.add(entries.explain(error))
    return f"cannot be checked: {entries.explain(error)}"


def judge(path, around):
    """Args:
        path: an entry of the temp directory.
        around: the Around of this run.

    Returns:
        What was found in it and why it stays, or None as the reason.
    """
    glance = tree = entries.glance(path)
    try:
        reason = mounts.mounted(path)
        if reason is None:
            tree = entries.look(path)
            reason = keep_reason(tree, around)
    except OSError as error:
        reason = unreadable(around, error)
    return tree, f"{reason}; its size was not read" if tree is glance else reason


def last_look(around, tree):
    """Args:
        around: the Around of this run.
        tree: what `entries.look` found, moved since then.

    Returns:
        Why it has to stay after all, or None.
    """
    try:
        if not entries.unchanged(tree) or entries.in_use(tree):
            return "changed while it was checked"
        return mounts.mounted(tree.path)
    except OSError as error:
        return unreadable(around, error)
