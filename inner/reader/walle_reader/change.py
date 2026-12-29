import os
import re
import subprocess
from dataclasses import dataclass

from walle_reader.table import Waits

COMMIT = re.compile(r"[0-9a-f]{40}")
LINK = re.compile(r":(?:160000|[0-7]{6} 160000) ")
MODEL = re.compile(r"^Model:[ \t]*(\S.*?)[ \t]*$", re.MULTILINE)
SECONDS = 120
SENTENCE = 400
PLAIN = ("--no-ext-diff", "--no-textconv", "--no-renames", "--no-color", "--ignore-submodules=none")
CALM = {
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_NO_REPLACE_OBJECTS": "1",
    "GIT_TERMINAL_PROMPT": "0",
    "LC_ALL": "C.UTF-8",
}


class AskError(Exception):
    pass


@dataclass(frozen=True)
class Ask:
    """Args:
        repo: folder of a clone that holds both commits.
        base: newest commit of the project the change goes to.
        commit: newest commit of the change.
        name: name of the change that stays the same when it is mended, such as its repository and branch.
        purpose: one sentence that says what the change is for.
    """

    repo: str
    base: str
    commit: str
    name: str
    purpose: str


@dataclass(frozen=True)
class Change:
    """Args:
        writers: names of the models that wrote it.
        paths: every file it changes.
        patch: the change itself.
        around: name to text of the changed files, as they are with the change.
        rules: name to text of what the project expects, without the change.
    """

    writers: tuple
    paths: tuple
    patch: str
    around: dict
    rules: dict


def check(ask):
    """Args:
        ask: what the caller wants to know.

    Raises:
        AskError: it is no commit, no name or no single sentence.
    """
    for word, value in (("base", ask.base), ("commit", ask.commit)):
        if COMMIT.fullmatch(value) is None:
            raise AskError(f"{word} must be a full commit id")
    for word, value in (("name", ask.name), ("purpose", ask.purpose)):
        if not value.isprintable() or not value.strip() or len(value) > SENTENCE:
            raise AskError(f"{word} must be one line of at most {SENTENCE} letters")


def git(repo, *words):
    """Args:
        repo: folder of a clone.
        words: a command of git that only reads.

    Returns:
        What it wrote.

    Raises:
        Waits: git does not answer, or it is no text.
    """
    command = ["git", "-C", repo, "-c", "core.quotePath=false", "-c", "core.fsmonitor=false"]
    command += ["-c", "log.showSignature=false", *words]
    try:
        done = subprocess.run(
            command, env=os.environ | CALM, stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=SECONDS
        )
        return done.stdout.decode("utf-8")
    except UnicodeDecodeError as error:
        raise Waits("It holds a file that is no readable text.") from error
    except (OSError, subprocess.SubprocessError) as error:
        raise Waits("Its commits are not in the copy here.") from error


def writers(repo, span):
    """Args:
        repo: folder of a clone.
        span: the commits of the change.

    Returns:
        The names of the models that wrote them. A merge that only joins what others wrote has no writer of its own.

    Raises:
        Waits: a commit does not say which one, or there is none.
    """
    own = git(repo, "rev-list", "--no-merges", span).split()
    merges = git(repo, "rev-list", "--merges", span).split()
    own += [merge for merge in merges if git(repo, "show", "--cc", "--format=", *PLAIN, merge).strip()]
    names = [MODEL.findall(git(repo, "log", "-1", "--format=%B", commit)) for commit in own]
    if not names or not all(names):
        raise Waits("A commit of it does not say which AI wrote it.")
    return tuple(sorted({name for found in names for name in found}))


def readable(repo, span):
    """Args:
        repo: folder of a clone.
        span: the commits of the change.

    Raises:
        Waits: it takes another state of a submodule, and what is in there lies in another project.
    """
    if LINK.search(git(repo, "diff", *PLAIN, "--raw", "-z", span)):
        raise Waits("It changes which state of another project is used, and nobody can read that here.")


def texts(repo, commit, paths):
    """Args:
        repo: folder of a clone.
        commit: where the files are read.
        paths: files that may be there.

    Returns:
        The text of each one that is there.
    """
    there = git(repo, "ls-tree", "-r", "-z", "--name-only", commit).split("\0")
    return {path: git(repo, "show", f"{commit}:{path}") for path in paths if path in there}


def read(ask, rules):
    """Args:
        ask: a checked ask.
        rules: names of files in which a project tells what it expects.

    Returns:
        The change.

    Raises:
        Waits: nobody could judge it as text, or a commit does not name its writer.
    """
    start = git(ask.repo, "merge-base", ask.base, ask.commit).strip()
    span = f"{start}..{ask.commit}"
    said = writers(ask.repo, span)
    readable(ask.repo, span)
    counts = [row.split("\t", 2) for row in git(ask.repo, "diff", *PLAIN, "--numstat", "-z", span).split("\0") if row]
    paths = tuple(path for _, _, path in counts)
    if not paths:
        raise Waits("It changes nothing.")
    if any(added == "-" for added, _, _ in counts) or not all(path.isprintable() for path in paths):
        raise Waits("It holds a file that is no readable text.")
    return Change(
        writers=said,
        paths=paths,
        patch=git(ask.repo, "diff", *PLAIN, span),
        around=texts(ask.repo, ask.commit, paths),
        rules=texts(ask.repo, start, rules),
    )
