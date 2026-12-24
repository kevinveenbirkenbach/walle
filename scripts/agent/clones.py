import errno
import os
import re
import stat
import subprocess
from dataclasses import dataclass

from entries import PATIENCE, below, explain, plain

AGENT_USER = "hermes"
GIT_FOLDER_PARTS = {"HEAD", "refs", "packed-refs"}
OTHER_TOOLS = (".hg", ".svn", ".bzr", "_darcs", ".fslckout", ".pijul")
REBUILT = ("/node_modules/", "/.venv/", "/__pycache__/")
LEFT_OVER = (
    "rebase-apply",
    "rebase-merge",
    "sequencer",
    "MERGE_HEAD",
    "CHERRY_PICK_HEAD",
    "REVERT_HEAD",
    "BISECT_LOG",
    "locked",
)
QUIET = {"GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"}
HONEST = (
    "core.fsmonitor=false",
    "core.trustctime=true",
    "core.checkStat=default",
    "core.fileMode=true",
    "core.ignoreCase=false",
    "filter.lfs.clean=",
    "filter.lfs.process=",
    "filter.lfs.required=false",
)
STATUS = ("--porcelain", "--untracked-files=normal", "--ignored=traditional", "--ignore-submodules=none")
STASH = re.compile(r"\w+ \w[ \w]*\t(WIP on|On) .*|[ \w]*\t(index|untracked files) on [^:]+: [0-9a-f]{4,} .*")
NO_FILE = (errno.ENOENT, errno.ENOTDIR, errno.ELOOP, errno.ENAMETOOLONG)
NO_FILTER = {"", "unspecified", "unset", "lfs"}
LONGEST_LIST = 1 << 20


class Unreadable(Exception):
    pass


@dataclass
class State:
    dirty: int
    unpushed: int
    stash: int
    remotes: int
    notes: list

    @property
    def open_work(self):
        return bool(self.dirty or self.unpushed or self.stash or self.remotes <= 0 or self.notes)


@dataclass
class Clone:
    path: str
    entry: str
    known: list


def ask(repo, args, given):
    """Args:
        repo: the folder git works in.
        args: a git command that only reads.
        given: what the command gets as its input.

    Returns:
        What git printed.

    Raises:
        Unreadable: git failed, warned or took too long, so its answer may miss something.
    """
    kept = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    settings = [word for setting in HONEST for word in ("-c", setting)]
    command = ["runuser", "-u", AGENT_USER, "--", *PATIENCE, "git", "-C", repo, *settings, *args]
    try:
        done = subprocess.run(
            command,
            input=os.fsencode(given),
            capture_output=True,
            env=kept | QUIET,
            check=False,
            start_new_session=True,
        )
    except FileNotFoundError as error:
        raise Unreadable(f"{error.filename} is missing") from error
    if done.returncode != 0 or done.stderr:
        said = re.sub(r"//[^/@\s]*@", "//", os.fsdecode(done.stderr)).strip().splitlines()
        raise Unreadable(plain(said[0]) if said else f"git {args[0]} ended with {done.returncode}")
    return os.fsdecode(done.stdout)


def git(repo, *args):
    return ask(repo, args, "")


def changed_files(repo):
    lines = git(repo, "status", *STATUS).splitlines()
    kept = [line for line in lines if not (line.startswith("!! ") and f"/{line[3:]}".endswith(REBUILT))]
    marked = [
        row for row in git(repo, "ls-files", "--sparse", "-v", "-z").split("\0") if row[:1] == "S" or row[:1].islower()
    ]
    return len(kept) + sum(os.path.lexists(os.path.join(repo, row[2:])) for row in marked)


def read_list(path):
    """Args:
        path: a file that names one folder per line.

    Returns:
        Its lines, or nothing when it is a folder or a pipe.

    Raises:
        Unreadable: it is a link, too long, or holds what is no path.
    """
    handle = os.open(path, os.O_PATH | os.O_NOFOLLOW)
    try:
        mode = os.fstat(handle).st_mode
        if stat.S_ISLNK(mode):
            raise Unreadable(f"{plain(path)} is a link")
        if not stat.S_ISREG(mode):
            return []
        with open(f"/proc/self/fd/{handle}", "rb") as file:
            text = file.read(LONGEST_LIST + 1)
    finally:
        os.close(handle)
    if len(text) > LONGEST_LIST or b"\0" in text:
        raise Unreadable(f"{plain(path)} is no list of folders")
    return text.splitlines()


def lenders(folder):
    """Args:
        folder: a clone or a bare clone.

    Returns:
        The object folders of other clones that it reads from.

    Raises:
        Unreadable: its list of them cannot be read.
    """
    for objects in (os.path.join(folder, ".git", "objects"), os.path.join(folder, "objects")):
        try:
            names = read_list(os.path.join(objects, "info", "alternates"))
        except OSError as error:
            if error.errno not in NO_FILE:
                raise
            continue
        return [os.path.realpath(os.path.join(objects, os.fsdecode(name))) for name in names]
    return []


def survives(clone, remote):
    """Args:
        clone: the Clone that has the remote.
        remote: the name of the remote.

    Returns:
        Whether what was pushed there is still there when the entry is gone.
    """
    url = git(clone.path, "remote", "get-url", remote).removesuffix("\n")
    if ":" in url.partition("/")[0] and not url.startswith("file:"):
        return True
    folder = os.path.realpath(os.path.join(clone.path, url.removeprefix("file://")))
    needed = [folder, *lenders(folder)]
    return os.path.isdir(folder) and not any(below(name, clone.entry) for name in needed)


def remote_refs(clone):
    """Args:
        clone: the Clone whose remotes are asked.

    Returns:
        For every remote that answers with something: its name, and what each
        of its branches, tags and other refs points to right now.
    """
    found = {}
    for remote in git(clone.path, "remote").splitlines():
        if survives(clone, remote):
            rows = [row.split("\t", 1) for row in git(clone.path, "ls-remote", remote).splitlines()]
            if rows:
                found[remote] = {name: commit for commit, name in rows}
    return found


def moved_on(repo, remote, refs):
    """Args:
        repo: the clone.
        remote: the name of a remote.
        refs: what the remote has right now.

    Returns:
        Commits the remote says it has, for branches that moved on to a
        commit this clone does not know.
    """
    asked = [
        f"refs/remotes/{remote}/{name.removeprefix('refs/heads/')}" for name in refs if name.startswith("refs/heads/")
    ]
    here = git(repo, "for-each-ref", "--format=%(refname)", f"refs/remotes/{remote}/").splitlines()
    tips = [f"--negotiation-tip={name}" for name in here if name in asked]
    return git(repo, "fetch", "--negotiate-only", *tips, remote).split() if tips else []


def lost_commits(clone, there):
    """Args:
        clone: the Clone to look at.
        there: commits that are on a remote.

    Returns:
        How many commits nothing names any more, as they stay behind when a
        worktree is taken out. A stash that was taken back or dropped does
        not count.
    """
    shared = git(clone.path, "rev-parse", "--path-format=absolute", "--git-common-dir").removesuffix("\n")
    if not below(shared, clone.entry):
        return 0
    kinds = git(clone.path, "cat-file", "--batch-all-objects", "--batch-check=%(objecttype) %(objectname)").splitlines()
    wanted = [row.removeprefix("commit ") for row in kinds if row.startswith("commit ")]
    limits = [f"^{commit}" for commit in there]
    command = ("rev-list", "--ignore-missing", "--stdin", "--not", "--all", "--reflog")
    lost = ask(clone.path, command, "\n".join([*wanted, *limits]))
    if not lost:
        return 0
    about = ask(clone.path, ("log", "--no-walk", "--format=%P%x09%s", "--stdin"), lost).splitlines()
    return sum(not STASH.fullmatch(row) for row in about)


def unpushed_commits(clone, found):
    """Args:
        clone: the Clone to look at.
        found: what `remote_refs` found.

    Returns:
        How many commits no remote is known to have.
    """
    repo = clone.path
    there = {commit for refs in found.values() for commit in refs.values()}
    there.update(commit for remote, refs in found.items() for commit in moved_on(repo, remote, refs))
    limits = "\n".join(f"^{commit}" for commit in there)
    named = int(ask(repo, ("rev-list", "--count", "--ignore-missing", "--all", "--reflog", "--stdin"), limits))
    branches = int(git(repo, "rev-list", "--count", "--branches", "--not", "--remotes"))
    return max(named + lost_commits(clone, there), branches)


def unpushed_objects(repo, found):
    there = {commit for refs in found.values() for commit in refs.values()}
    rows = [row.split(" ") for row in git(repo, "for-each-ref", "--format=%(objecttype) %(objectname)").splitlines()]
    return sum(kind != "commit" and name not in there for kind, name in rows)


def unpushed(clone):
    found = remote_refs(clone)
    return unpushed_commits(clone, found) + unpushed_objects(clone.path, found), len(found)


def stashes(repo):
    return len(git(repo, "stash", "list").splitlines())


def worktree_note(clone):
    shared = git(clone.path, "rev-parse", "--path-format=absolute", "--git-common-dir").removesuffix("\n")
    if not below(shared, clone.entry):
        return []
    rows = git(clone.path, "worktree", "list", "--porcelain", "-z").split("\0")
    trees = [row.removeprefix("worktree ") for row in rows if row.startswith("worktree ")]
    gone = [f"its worktree is not where it was: {plain(tree)}" for tree in trees if not os.path.exists(tree)]
    away = [tree for tree in trees if os.path.exists(tree) and not below(tree, clone.entry)]
    return gone + [f"a worktree in another place needs it: {plain(tree)}" for tree in away]


def submodule_notes(clone):
    """Args:
        clone: the Clone to look at.

    Returns:
        A note for every submodule that was never fetched and whose folder
        holds files all the same. Git does not speak of them.
    """
    rows = git(clone.path, "ls-files", "--sparse", "-s", "-z").split("\0")
    names = [row.split("\t", 1)[1] for row in rows if row.startswith("160000 ")]
    folders = [(name, os.path.join(clone.path, name)) for name in names]
    empty = [(name, folder) for name, folder in folders if folder not in clone.known and os.path.isdir(folder)]
    return [f"files in the empty submodule {plain(name)}" for name, folder in empty if os.listdir(folder)]


def filter_notes(clone):
    """Args:
        clone: the Clone to look at.

    Returns:
        A note for every filter that files of the clone go through. What it
        takes out is no change for git, even after its settings are gone.
    """
    names = git(clone.path, "ls-files", "--sparse", "-z")
    used = set(ask(clone.path, ("check-attr", "--stdin", "-z", "filter"), names).split("\0")[2::3]) - NO_FILTER
    return [f"the filter {plain(name)} may hide changes" for name in sorted(used)]


def large_file_note(clone):
    data = git(clone.path, "rev-parse", "--path-format=absolute", "--git-path", "lfs/objects").removesuffix("\n")
    elsewhere = "lfs.storage" in git(clone.path, "config", "--list", "--name-only", "-z").split("\0")
    here = below(data, clone.entry) and os.path.exists(data)
    return ["large files of git lfs may be on no remote"] if here or elsewhere else []


def obstacles(clone):
    top = git(clone.path, "rev-parse", "--show-toplevel").removesuffix("\n")
    data = git(clone.path, "rev-parse", "--absolute-git-dir").removesuffix("\n")
    if os.path.lexists(os.path.join(clone.path, ".git")):
        fits = top == clone.path
    else:
        fits = data == clone.path and top in clone.known
    if not fits:
        return ["git works in another folder"]
    left = [name for name in LEFT_OVER if os.path.lexists(os.path.join(data, name))]
    checks = (worktree_note, submodule_notes, filter_notes, large_file_note)
    return [f"unfinished: {name}" for name in left] + [note for check in checks for note in check(clone)]


def answer(question, about, unknown, notes):
    """Args:
        question: a function that asks git.
        about: what it gets.
        unknown: the answer when git cannot tell.
        notes: gets a line that says why git cannot tell.

    Returns:
        The answer.
    """
    try:
        return question(about)
    except Unreadable as error:
        notes.append(str(error))
        return unknown


def clone_state(clone):
    """Args:
        clone: the Clone to look at.

    Returns:
        Its State. A number git cannot tell is -1, and a note says why.
    """
    notes = []
    dirty = answer(changed_files, clone.path, -1, notes)
    commits, remotes = answer(unpushed, clone, (-1, -1), notes)
    stash = answer(stashes, clone.path, -1, notes)
    notes.extend(answer(obstacles, clone, [], notes))
    return State(dirty, commits, stash, remotes, list(dict.fromkeys(notes)))


def folders_inside(tree):
    names = {}
    for path in tree.stamps:
        folder, name = os.path.split(path)
        names.setdefault(folder, set()).add(name)
    return names


def repositories(tree):
    """Args:
        tree: what `entries.look` found.

    Returns:
        Every folder in it that git may use: working trees, bare clones and
        the kept data of submodules.
    """
    return [
        os.path.normpath(os.path.join(tree.real, folder))
        for folder, inside in folders_inside(tree).items()
        if ".git" in inside
        or (os.path.basename(folder) != ".git" and "objects" in inside and inside & GIT_FOLDER_PARTS)
    ]


def states(tree):
    """Args:
        tree: what `entries.look` found.

    Returns:
        Path inside the tree and State of every clone in it, read one by one.
    """
    known = repositories(tree)
    return ((os.path.relpath(path, tree.real), clone_state(Clone(path, tree.real, known))) for path in known)


def other_tool(tree):
    found = [path for path in tree.stamps if os.path.basename(path) in OTHER_TOOLS]
    return f"holds a repository that is not git: {plain(found[0])}" if found else None


def borrowed(folders):
    """Args:
        folders: where clones lie.

    Returns:
        Every clone in them that reads from another one and what it reads,
        and a line for every clone or folder that does not let itself be asked.
    """
    found = []
    troubles = []

    def closed(error):
        if not isinstance(error, FileNotFoundError):
            troubles.append(explain(error))

    roots = [
        root
        for folder in folders
        for root, dirs, _ in os.walk(folder, onerror=closed)
        if {".git", "objects"} & set(dirs)
    ]
    for root in roots:
        try:
            found += [(os.path.realpath(root), lent) for lent in lenders(root)]
        except (OSError, Unreadable) as error:
            troubles.append(explain(error))
    return found, troubles
