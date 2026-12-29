import json
import os
import re
import subprocess
import tempfile
from http.client import HTTPException
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

LIMIT = 16 * 1024 * 1024
ANSWER_WITHIN = 20
HISTORY_WITHIN = 300
PAGE = 100
NOT_THERE = (401, 404, 410)
SERVICE = b"# service=git-upload-pack\n"
PARTS = 2
KEPT = re.compile(r"refs/(?:heads|tags)/.+(?<!\^\{\})")
HEAD = re.compile(r"(?:^| )symref=HEAD:(refs/heads/\S+)")
NAME = re.compile(r"[A-Za-z0-9._-]*[A-Za-z0-9_-][A-Za-z0-9._-]*")
WITHOUT_KEYS = {"GIT_ASKPASS": "", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
EVERYTHING = ("+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*", "+refs/pull/*/head:refs/pull/*")


class Silent(Exception):
    pass


class Listed(NamedTuple):
    name: str
    fork: bool


class Refs(NamedTuple):
    commits: dict
    head: str


def environment():
    """
    Returns:
        What a call of git gets, without anything that would lead it to another repository than the one it is told.
    """
    return {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}


def path_of(url):
    return urlsplit(url).path.casefold()


def fetched(url):
    """
    Args:
        url: an address that needs no login.

    Returns:
        The answer, or None when a visitor finds nothing there or is sent to another place.

    Raises:
        Silent: no whole answer came.
    """
    try:
        with urlopen(Request(url, headers={"User-Agent": "walle-check-copies"}), timeout=ANSWER_WITHIN) as response:
            body, place = response.read(LIMIT + 1), response.geturl()
    except HTTPError as error:
        error.close()
        if error.code in NOT_THERE:
            return None
        raise Silent from None
    except (OSError, HTTPException):
        raise Silent from None
    if len(body) > LIMIT:
        raise Silent
    return body if path_of(place) == path_of(url) else None


def packets(body):
    """
    Args:
        body: what a Git server answers.

    Returns:
        The lines in it, an empty one where a part ends.

    Raises:
        ValueError: it is no such answer, or only the first half of one.
    """
    found, at = [], 0
    while at < len(body):
        size = int(body[at : at + 4], 16)
        found.append(body[at + 4 : at + size])
        at += max(size, 4)
    if at != len(body) or not found or found[-1]:
        raise ValueError
    return found


def refs(repository):
    """
    Args:
        repository: its address, without the ending .git.

    Returns:
        The commit of every branch and tag and the name of the main branch, or None when a visitor finds none there.

    Raises:
        Silent: the server gave no usable answer.
    """
    body = fetched(f"{repository}.git/info/refs?service=git-upload-pack")
    if body is None:
        return None
    try:
        lines = [line.decode() for line in packets(body)]
    except ValueError:
        raise Silent from None
    if lines[0].encode() != SERVICE or lines.count("") < PARTS:
        raise Silent
    commits, head = {}, ""
    for line in lines[1:]:
        entry, _, abilities = line.partition("\0")
        commit, _, name = entry.strip().partition(" ")
        head = head or "".join(HEAD.findall(abilities.strip())[:1])
        if KEPT.fullmatch(name):
            commits[name] = commit
    return Refs(commits, head)


def listed(interface, account):
    """
    Args:
        interface: address of the interface of the server.
        account: whose repositories are asked for.

    Returns:
        All public ones, or None when there is no such account.

    Raises:
        Silent: the server gave no usable answer.
    """
    repositories, page = [], 1
    while True:
        body = fetched(f"{interface}/users/{account}/repos?type=owner&per_page={PAGE}&page={page}")
        if body is None:
            return None
        try:
            found = [Listed(each["name"], bool(each["fork"])) for each in json.loads(body) if not each["private"]]
            whole = len(json.loads(body))
        except (ValueError, KeyError, TypeError):
            raise Silent from None
        if not all(isinstance(each.name, str) and NAME.fullmatch(each.name) for each in found):
            raise Silent
        repositories += found
        if whole < PAGE:
            return sorted(repositories)
        page += 1


def fetched_into(folder, repository, *fetch):
    """
    Args:
        folder: an empty folder that gets a part of the repository.
        repository: its address, without the ending .git.
        fetch: which part, as arguments of git fetch.

    Returns:
        A function that runs git there without any key and gives its answer.

    Raises:
        Silent: the part did not arrive.
    """

    def git(*words):
        try:
            return subprocess.run(
                ["git", "-C", folder, *words],
                capture_output=True,
                check=True,
                env=environment() | WITHOUT_KEYS | {"HOME": folder},
                text=True,
                timeout=HISTORY_WITHIN,
            ).stdout
        except (subprocess.SubprocessError, OSError):
            raise Silent from None

    git("init", "--quiet", "--bare")
    git("remote", "add", "origin", f"{repository}.git")
    git("fetch", "--quiet", "--no-tags", *fetch)
    return git


def still_there(repository, branch, commit):
    """
    Args:
        repository: its address, without the ending .git.
        branch: full name of the branch.
        commit: the one that is looked for.

    Returns:
        Whether the history of the branch holds the commit.

    Raises:
        Silent: the history did not arrive.
    """
    with tempfile.TemporaryDirectory() as folder:
        git = fetched_into(folder, repository, "--filter=tree:0", "origin", f"+{branch}:refs/heads/now")
        return commit in git("rev-list", "refs/heads/now").split()


def files(repository, whole):
    """
    Args:
        repository: its address, without the ending .git.
        whole: whether the history counts too, and not only what each branch, tag and pull request holds today.

    Returns:
        The fingerprint of every file in it. No content is loaded.

    Raises:
        Silent: the list did not arrive.
    """
    depth = [] if whole else ["--depth=1"]
    with tempfile.TemporaryDirectory() as folder:
        git = fetched_into(folder, repository, "--filter=blob:none", *depth, "origin", *EVERYTHING)
        found = git("rev-list", "--objects", "--all", "--missing=print")
    return {line.lstrip("?").split(" ")[0] for line in found.splitlines()}
