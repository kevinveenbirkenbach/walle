import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from .outside.shell import Refused
from .settings import Mistake, whole

SAFE = re.compile(r"[A-Za-z0-9][\w.+/:-]*", re.ASCII)
LOGIN = re.compile(r"://[^/]*@")
EMPTY = re.compile(r"\s*(?:#.*|---|\.\.\.)?")
LINE = re.compile(r" *(?P<key>[^\s#:][^:]*):(?:\s+(?P<value>[^\s#].*?))?(?:\s+#.*)?\s*")
SCALAR = re.compile("(?P<quote>[\"']?)(?P<text>[^\"'\\s#]+)(?P=quote)")


@dataclass(frozen=True)
class Entry:
    file: Path
    role: str
    url: str
    version: str


def children(lines, start, indent):
    """
    Args:
        lines: The lines of a YAML file.
        start: The line of a key.
        indent: How far that key stands in, -1 for the whole file.

    Returns:
        The keys directly below it, with their line, how far they stand in and their value.
    """
    found, depths = {}, []
    for number, text in enumerate(lines[start + 1 :], start + 1):
        if EMPTY.fullmatch(text):
            continue
        here = len(text) - len(text.lstrip(" "))
        if here <= indent:
            break
        depths.append(here)
        match = LINE.fullmatch(text)
        if here == depths[0] and match:
            found[match["key"].strip("\"'")] = (number, here, match["value"])
    return found


def plain(file, keys, name):
    """
    Args:
        file: The path of an inventory.
        keys: What children() found below source.
        name: The key that is read.

    Returns:
        Its line and its value.
    """
    number, _, value = keys[name]
    found = SCALAR.fullmatch(value) if value else None
    if not found:
        raise Mistake(f"{file}:{number + 1} has to hold one plain value")
    if LOGIN.search(found["text"]):
        raise Mistake(f"{file}:{number + 1} holds a login, which does not belong there")
    return number, found["text"]


def sources(file, lines):
    """
    Args:
        file: The path of an inventory.
        lines: Its lines.

    Yields:
        Per role with a source of its own: its name, the line and value of url, and of version.
    """
    top = children(lines, -1, -1)
    if "applications" not in top:
        return
    number, indent, _ = top["applications"]
    for role, (at, depth, _) in children(lines, number, indent).items():
        below = children(lines, at, depth)
        if "source" not in below:
            continue
        start, inner, value = below["source"]
        keys = children(lines, start, inner)
        if value or not {"url", "version"} <= keys.keys():
            raise Mistake(f"{file}:{start + 1} source of {role} has to name url and version, one per line")
        yield role, plain(file, keys, "url"), plain(file, keys, "version")


def read(files):
    """
    Args:
        files: The inventory and the small file beside it.

    Returns:
        One entry per role that names a repository.
    """
    found = []
    for file in files:
        if not file.is_file():
            raise Mistake(f"{file} is missing")
        lines = whole(file).splitlines()
        found += [Entry(file, role, url[1], version[1]) for role, url, version in sources(file, lines)]
    return found


def is_safe(value):
    """
    Args:
        value: A name that comes from outside.

    Returns:
        Whether it is a plain word to YAML and to the templates of Ansible.
    """
    return SAFE.fullmatch(value) is not None


def point_to(entry, url, version):
    """
    Args:
        entry: The role as the inventory names it now.
        url: The repository it names from now on.
        version: The release it names from now on.
    """
    file = entry.file.resolve()
    lines = file.read_text(encoding="utf-8").splitlines(keepends=True)
    for role, old_url, old_version in sources(file, [line.rstrip("\r\n") for line in lines]):
        if role == entry.role and (old_url[1], old_version[1]) != (entry.url, entry.version):
            raise Refused(f"the inventory names something else for {role} since this run began", 0)
        if role == entry.role:
            for (number, old), new in ((old_url, url), (old_version, version)):
                key, value = lines[number].split(":", 1)
                quoted, named = re.compile(f"([\"']?){re.escape(old)}\\1"), f'"{new}"'
                lines[number] = f"{key}:{quoted.sub(named, value, count=1)}"
    draft = file.with_name(f"{file.name}.upstream")
    draft.write_text("".join(lines), encoding="utf-8")
    shutil.copymode(file, draft)
    if Entry(entry.file, entry.role, url, version) not in [
        Entry(entry.file, each.role, each.url, each.version) for each in read([draft])
    ]:
        draft.unlink()
        raise Mistake(f"{file} could not be changed for {entry.role}")
    with draft.open("rb") as written:
        os.fsync(written.fileno())
    os.replace(draft, file)
