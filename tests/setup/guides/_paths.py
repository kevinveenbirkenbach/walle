import posixpath
import re
from urllib.parse import unquote

from tests.setup.guides._markdown import EXTERNAL, PLACEHOLDER

PATH_BREAK = re.compile(r"[\s\"'`,;()\[\]{}|=<>]+")
PATH_END = re.compile(r"(?:#.*|:\d+(?:-\d+)?)?[.:!?]*$")
ELSEWHERE = re.compile(r"[/~]|[^/]*[*:.@]")
LINES = re.compile(r"L(\d+)(?:C\d+)?(?:-L(\d+)(?:C\d+)?)?")


def path_words(pieces):
    """Args:
        pieces: code spans or lines of code blocks.

    Returns:
        (line, word) for every word in them that could be a path, with a * in
        the place of a placeholder.
    """
    return [
        (line, PATH_END.sub("", word))
        for line, text in pieces
        for word in PATH_BREAK.split(PLACEHOLDER.sub("*", text))
    ]


def is_ours(repository, word):
    """Args:
        repository: the Repository.
        word: a word with a slash.

    Returns:
        True when it starts with a folder of this repository, or when it is a
        relative path to a file this repository holds once, in another folder.
    """
    path = posixpath.normpath(word)
    if path.split("/")[0] in repository.top_folders:
        return True
    held = repository.named(posixpath.basename(path))
    return (
        len(held) == 1
        and "/" in held[0]
        and not f"/{held[0]}".endswith(f"/{path}")
        and not ELSEWHERE.match(word)
    )


def named_paths(repository, guide):
    """Args:
        repository: the Repository.
        guide: a Guide.

    Returns:
        (line, path) for every path of this repository. In a shell command, a
        file name with an ending counts without a folder too.
    """
    return [
        (line, posixpath.normpath(word))
        for line, word in path_words(guide.spans + guide.commands)
        if "/" in word and is_ours(repository, word)
    ] + [
        (line, word)
        for line, word in path_words(guide.commands)
        if "." in word and repository.named(word)
    ]


def missing_paths(repository, guide):
    """Args:
        repository: the Repository.
        guide: a Guide.

    Returns:
        (line, message) for every named path that leads nowhere, from the root
        of the repository or from the guide. An example path is a pattern.
    """
    folder = posixpath.dirname(guide.path)
    return [
        (line, f"{path} does not exist")
        for line, path in named_paths(repository, guide)
        if not repository.holds(path)
        and not repository.holds(posixpath.join(folder, path))
    ]


def anchor_exists(repository, path, anchor, anchors):
    """Args:
        repository: the Repository.
        path: a tracked file or folder.
        anchor: what the link names behind the #.
        anchors: function from the path of a Markdown file to its anchors.

    Returns:
        True for a heading of a Markdown file and for lines another file has.
    """
    if path.endswith(".md"):
        return anchor in anchors(path)
    lines = LINES.fullmatch(anchor)
    if not lines or path not in repository.files:
        return False
    first, last = int(lines[1]), int(lines[2] or lines[1])
    return 1 <= first <= last <= len(repository.read(path).removesuffix("\n").split("\n"))


def dead_links(repository, guide, anchors):
    """Args:
        repository: the Repository.
        guide: a Guide.
        anchors: function from the path of a Markdown file to its anchors.

    Returns:
        (line, message) for every link inside the repository without a file or
        a folder that git tracks, or whose anchor is no heading and no line.
    """
    known, found = repository.files | repository.folders | {guide.path}, []

    def headings(path):
        return guide.anchors if path == guide.path else anchors(path)

    for line, link in guide.links:
        if EXTERNAL.match(link):
            continue
        target, _, anchor = link.partition("#")
        target, path = unquote(target.partition("?")[0]), guide.path
        if target:
            base = "" if target.startswith("/") else posixpath.dirname(path)
            path = posixpath.normpath(posixpath.join(base, target.lstrip("/")))
        if path not in known:
            found.append(
                (line, f"the link {link} leads to {path}, which does not exist")
            )
        elif anchor not in ("", "top") and not anchor_exists(repository, path, unquote(anchor), headings):
            found.append((line, f"{path} has no heading with the anchor #{anchor}"))
    return found
