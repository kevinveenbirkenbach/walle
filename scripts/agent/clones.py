import os
import subprocess
from dataclasses import dataclass, field

from entries import below, plain, repositories

AGENT_USER = "hermes"
REBUILT = ("node_modules/", ".venv/", "__pycache__/")
UNFINISHED = ("rebase-apply", "rebase-merge", "sequencer", "MERGE_HEAD", "BISECT_LOG", "locked")
QUIET = {"GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"}
HONEST = ("core.fsmonitor=false", "core.untrackedCache=false", "core.trustctime=true", "core.checkStat=default")
STATUS = ("--porcelain", "--untracked-files=normal", "--ignored=traditional", "--ignore-submodules=none")


class Unreadable(Exception):
    pass


@dataclass
class State:
    dirty: int
    unpushed: int
    stash: int
    remotes: int
    notes: list = field(default_factory=list)

    @property
    def open_work(self):
        return bool(self.dirty or self.unpushed or self.stash or self.remotes <= 0 or self.notes)


def git(repo, *args):
    """Args:
        repo: the folder git works in.
        args: a git command that only reads.

    Returns:
        What git printed.

    Raises:
        Unreadable: git failed or warned, so its answer may miss something.
    """
    kept = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    settings = [word for setting in HONEST for word in ("-c", setting)]
    command = ["runuser", "-u", AGENT_USER, "--", "git", "-C", repo, *settings, *args]
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, env=kept | QUIET, check=False)
    except FileNotFoundError as error:
        raise Unreadable(f"{error.filename} is missing") from error
    if done.returncode != 0 or done.stderr:
        said = os.fsdecode(done.stderr).strip().splitlines()
        raise Unreadable(plain(said[0]) if said else f"git {args[0]} ended with {done.returncode}")
    return os.fsdecode(done.stdout)


def changed_files(repo, _entry):
    lines = git(repo, "status", *STATUS).splitlines()
    kept = [line for line in lines if not (line.startswith("!! ") and line.endswith(REBUILT))]
    marked = [row for row in git(repo, "ls-files", "-v", "-z").split("\0") if row[:1] == "S" or row[:1].islower()]
    return len(kept) + sum(os.path.lexists(os.path.join(repo, row[2:])) for row in marked)


def survives(repo, entry, remote):
    """Args:
        repo: the clone that has the remote.
        entry: the entry that would go.
        remote: the name of the remote.

    Returns:
        Whether what was pushed there is still there when the entry is gone.
    """
    url = git(repo, "remote", "get-url", remote).removesuffix("\n")
    if ":" in url.partition("/")[0] and not url.startswith("file:"):
        return True
    folder = os.path.realpath(os.path.join(repo, url.removeprefix("file://")))
    return not below(folder, entry) and bool(git(repo, "ls-remote", remote))


def live_remotes(repo, entry):
    return [name for name in git(repo, "remote").splitlines() if survives(repo, entry, name)]


def unpushed_commits(repo, entry):
    pushed = [f"--remotes={name}" for name in live_remotes(repo, entry)]
    return int(git(repo, "rev-list", "--count", "--all", "--reflog", "--not", *pushed))


def stashes(repo, _entry):
    return len(git(repo, "stash", "list").splitlines())


def remotes(repo, entry):
    return len(live_remotes(repo, entry))


def worktree_note(repo, entry):
    shared = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").removesuffix("\n")
    if not below(shared, entry):
        return []
    rows = git(repo, "worktree", "list", "--porcelain", "-z").split("\0")
    trees = [row.removeprefix("worktree ") for row in rows if row.startswith("worktree ")]
    return [] if all(below(tree, entry) for tree in trees) else ["a worktree in another place needs it"]


def obstacles(repo, entry, known):
    top = git(repo, "rev-parse", "--show-toplevel").removesuffix("\n")
    data = git(repo, "rev-parse", "--absolute-git-dir").removesuffix("\n")
    is_worktree = os.path.lexists(os.path.join(repo, ".git"))
    if top != repo if is_worktree else data != repo or top not in known:
        return ["git works in another folder"]
    left = [f"unfinished: {name}" for name in UNFINISHED if os.path.lexists(os.path.join(data, name))]
    return left + worktree_note(repo, entry)


def repo_state(repo, entry, known):
    """Args:
        repo: the real path of a folder git uses.
        entry: the real path of the entry that holds it.
        known: all such folders of the entry.

    Returns:
        Its State. A number git cannot tell is -1, and a note says why.
    """
    counts = []
    notes = []
    for count in (changed_files, unpushed_commits, stashes, remotes):
        try:
            counts.append(count(repo, entry))
        except Unreadable as error:
            counts.append(-1)
            notes.append(str(error))
    try:
        notes.extend(obstacles(repo, entry, known))
    except Unreadable as error:
        notes.append(str(error))
    return State(*counts, list(dict.fromkeys(notes)))


def states(tree):
    """Args:
        tree: what `entries.look` found.

    Returns:
        Path inside the tree and State of every clone in it, read one by one.
    """
    entry = os.path.realpath(tree.path)
    known = [os.path.join(entry, os.path.relpath(repo, tree.path)) for repo in repositories(tree)]
    real = [os.path.normpath(repo) for repo in known]
    return ((os.path.relpath(repo, entry), repo_state(repo, entry, real)) for repo in real)
