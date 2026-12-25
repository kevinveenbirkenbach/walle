from dataclasses import dataclass

NOTHING = "000000"
FILES = {"100644", "100755"}


@dataclass(frozen=True)
class Entry:
    """Args:
        mode: kind of a file as git writes it.
        blob: name of its content.
    """

    mode: str
    blob: str


@dataclass(frozen=True)
class Change:
    """Args:
        path: file that changes.
        old: what it was, or None for a new one.
        new: what it becomes, or None for one that goes away.
    """

    path: str
    old: Entry | None
    new: Entry | None


def entry(mode, blob):
    """Args:
        mode: kind of the file, or the mark for none.
        blob: name of its content.

    Returns:
        The entry, or None.
    """
    return None if mode == NOTHING else Entry(mode, blob)


def changes(git, start, end, limit):
    """Args:
        git: repository that holds both.
        start: commit before.
        end: commit after.
        limit: how long git may take, and how long the list may be.

    Returns:
        Every file that differs. A renamed file is one that goes and one that comes.

    Raises:
        TooMuch: the list is longer than that.
    """
    words = ["diff-tree", "-r", "-z", "--raw", "--no-renames", "--no-abbrev", start, end]
    parts = git.raw(*words, limit=limit).split(b"\0")[:-1]
    found = []
    for head, path in zip(parts[::2], parts[1::2], strict=True):
        old_mode, new_mode, old_blob, new_blob, _ = head.decode("ascii").removeprefix(":").split(" ")
        found.append(Change(path.decode("utf-8", errors="replace"), entry(old_mode, old_blob), entry(new_mode, new_blob)))
    return found


def files(git, commit):
    """Args:
        git: repository that holds the commit.
        commit: commit to list.

    Returns:
        Every file of it with its entry.
    """
    found = {}
    for line in git.raw("ls-tree", "-r", "-z", "--full-tree", commit).split(b"\0")[:-1]:
        head, path = line.split(b"\t", 1)
        mode, _, blob = head.decode("ascii").split(" ")
        found[path.decode("utf-8", errors="replace")] = Entry(mode, blob)
    return found


def sizes(git, blobs):
    """Args:
        git: repository that holds them.
        blobs: names of contents.

    Returns:
        Each with its bytes.
    """
    asked = "".join(f"{blob}\n" for blob in blobs).encode()
    answer = git.text("cat-file", "--batch-check=%(objectname) %(objectsize)", given=asked)
    return {blob: int(size) for blob, size in (line.split(" ") for line in answer.splitlines())}
