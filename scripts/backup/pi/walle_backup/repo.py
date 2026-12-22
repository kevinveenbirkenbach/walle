from __future__ import annotations

import concurrent.futures
import dataclasses
import datetime
import hashlib
import json
import os
import re
from pathlib import Path

from .config import HOME
from .run import Failure, call

CHUNK = 1 << 20
READERS = 2
GOOD = "good"
DAMAGED = "damaged"
FRESH = "unchecked"
NIGHT = "night"
SAFETY = "before-restore"
LIST = "withdrawn"
OWNERS = "owners="
WHOLE = "no snapshots would be modified"
HASH = re.compile(r"^[0-9a-f]{64}$")
CHECKED = ("data", "index", "keys", "snapshots")


@dataclasses.dataclass(frozen=True)
class Copy:
    id: str
    time: datetime.datetime
    tags: tuple[str, ...]
    path: str

    @property
    def good(self) -> bool:
        return GOOD in self.tags

    @property
    def kind(self) -> str:
        return SAFETY if SAFETY in self.tags else NIGHT

    @property
    def owners(self) -> str:
        """Returns:
            The packed owner map of the files.

        Raises:
            Failure: when the copy carries none.
        """
        for tag in self.tags:
            if tag.startswith(OWNERS):
                return tag.removeprefix(OWNERS)
        raise Failure(f"the copy of {self.name} does not say whom its files belong to")

    @property
    def day(self) -> str:
        return self.time.date().isoformat()

    @property
    def name(self) -> str:
        return self.time.strftime("%Y-%m-%dT%H:%M")


def parse(text: str) -> list[Copy]:
    """Args:
        text: what restic snapshots --json prints.

    Returns:
        The copies of the box, oldest first, without the saved deletion lists.
    """
    copies = []
    for entry in json.loads(text):
        tags = tuple(entry["tags"]) if "tags" in entry else ()
        if LIST in tags:
            continue
        stamp = re.sub(r"(\.\d{6})\d+", r"\1", entry["time"])
        time = datetime.datetime.fromisoformat(stamp).astimezone()
        copies.append(Copy(entry["id"], time, tags, entry["paths"][0]))
    return sorted(copies, key=lambda copy: copy.time)


class Repo:
    def __init__(self, address: str, *options: str):
        self.address = address
        self.options = options
        self.key = HOME / "key"

    def restic(self, *args: str) -> str:
        """Args:
            args: the restic command and its arguments.

        Returns:
            What restic prints.

        Raises:
            Failure: when the key is missing or restic reports an error.
        """
        if not self.key.is_file():
            raise Failure(f"{self.key} is missing; run make backup-install")
        place = {"RESTIC_REPOSITORY": self.address, "RESTIC_PASSWORD_FILE": str(self.key)}
        return call(["restic", *args[:1], "--no-cache", *self.options, *args[1:]], env=place)

    def unlock(self) -> None:
        self.restic("unlock", "--remove-all")

    def copies(self) -> list[Copy]:
        return parse(self.restic("snapshots", "--no-lock", "--json"))

    def add(self, path: str, tags: tuple[str, ...], afresh: bool) -> str:
        """Args:
            path: the folder to copy.
            tags: the marks the copy starts with; good is never one of them.
            afresh: whether to read every file, also those the last copy holds already.

        Returns:
            The id of the new copy.
        """
        marks = [part for tag in tags for part in ("--tag", tag)]
        out = self.restic("backup", "--json", "--no-scan", *(["--force"] if afresh else []), *marks, path)
        for line in reversed(out.splitlines()):
            entry = json.loads(line)
            if entry.get("message_type") == "summary":
                return entry["snapshot_id"]
        raise Failure("restic wrote no summary, so the copy does not count")

    def mark(self, copy_id: str, add: str, remove: str) -> None:
        self.restic("tag", "--add", add, "--remove", remove, copy_id)

    def delete(self, ids: list[str]) -> None:
        if ids:
            self.restic("forget", *ids)
        self.restic("prune", "--max-unused", "10%")

    def whole(self, copy_id: str) -> bool:
        """Args:
            copy_id: a copy.

        Returns:
            Whether every piece the copy needs is still there.
        """
        return WHOLE in self.restic("repair", "snapshots", "--dry-run", copy_id)


def _hash_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        # Exception: the page cache would answer with what was written, not with what the disk holds.
        os.posix_fadvise(source.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        while chunk := source.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def stored(folder: Path) -> set[Path]:
    """Args:
        folder: a repository on this machine.

    Returns:
        Every file whose name is the checksum of its content.

    Raises:
        Failure: when the folder holds no repository.
    """
    if not (folder / "config").is_file():
        raise Failure(f"{folder} holds no copies; is the data disk connected and make backup-install done?")
    return {path for part in CHECKED for path in (folder / part).rglob("*") if HASH.match(path.name)}


def changed(files: set[Path]) -> list[Path]:
    """Args:
        files: files named after their checksum.

    Returns:
        Those whose bytes no longer fit their name.
    """
    ordered = sorted(files)
    with concurrent.futures.ThreadPoolExecutor(READERS) as pool:
        return [path for path, digest in zip(ordered, pool.map(_hash_of, ordered), strict=True) if digest != path.name]


def mend(repo: Repo, damaged: list[Path]) -> None:
    """Args:
        repo: the repository on this machine.
        damaged: its files with changed bytes.

    Raises:
        Failure: when a key file is damaged, which nothing here can mend.
    """
    kinds = {path: path.relative_to(repo.address).parts[0] for path in damaged}
    if "keys" in kinds.values():
        raise Failure("the key file of the copies is damaged; take the copies of the second place")
    for path, kind in kinds.items():
        if kind in ("index", "snapshots"):
            path.unlink()
    if "index" in kinds.values():
        repo.restic("repair", "index")
    packs = [path.name for path, kind in kinds.items() if kind == "data"]
    if packs:
        repo.restic("repair", "packs", *packs)
