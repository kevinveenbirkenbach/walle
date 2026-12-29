from __future__ import annotations

import concurrent.futures
import dataclasses
import datetime
import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path

from .config import HOME
from .run import Failure, call

CHUNK = 1 << 20
READERS = 2
GOOD = "good"
DAMAGED = "damaged"
FRESH = "unchecked"
PATCHED = "repaired"
NIGHT = "night"
SAFETY = "before-restore"
LIST = "withdrawn"
OWNERS = "owners="
SALVAGE = ".salvage"
WHOLE = "no snapshots would be modified"
HASH = re.compile(r"^[0-9a-f]{64}$")
CHECKED = ("data", "index", "keys", "snapshots")
NEEDED = (0, 17)
VERSION = re.compile(r"restic (\d+)\.(\d+)")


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
    def hurt(self) -> bool:
        return DAMAGED in self.tags and PATCHED not in self.tags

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


def need_restic() -> str:
    """Returns:
        That the restic of this Pi is new enough.

    Raises:
        Failure: when restic is missing or too old to give a copy another date.
    """
    said = call(["restic", "version"]).partition("\n")[0]
    found = VERSION.match(said)
    if found is None or tuple(map(int, found.groups())) < NEEDED:
        least = ".".join(map(str, NEEDED))
        raise Failure(f"the backup needs restic {least} or newer, and the Pi has: {said}; Debian 13 brings a newer one")
    return f"OK: {said} is new enough"


class Repo:
    def __init__(self, address: str, *options: str, end: float | None = None):
        self.address = address
        self.options = options
        self.end = end
        self.key = HOME / "key"

    def restic(self, *args: str, cwd: Path | None = None) -> str:
        """Args:
            args: the restic command and its arguments.
            cwd: the folder restic works in.

        Returns:
            What restic prints.

        Raises:
            Failure: when the key is missing, the time is over or restic reports an error.
        """
        if not self.key.is_file():
            raise Failure(f"{self.key} is missing; run make backup-install")
        place = {"RESTIC_REPOSITORY": self.address, "RESTIC_PASSWORD_FILE": str(self.key)}
        place["RESTIC_PROGRESS_FPS"] = "0.01"
        left = None if self.end is None else max(1, self.end - time.monotonic())
        return call(["restic", *args[:1], "--no-cache", *self.options, *args[1:]], env=place, cwd=cwd, timeout=left)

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

    def redate(self, copy_id: str, moment: datetime.datetime) -> None:
        self.restic("rewrite", "--forget", "--new-time", moment.strftime("%Y-%m-%d %H:%M:%S"), copy_id)

    def patch(self, copy_id: str) -> None:
        self.restic("repair", "snapshots", "--forget", copy_id)

    def forget(self, ids: list[str]) -> None:
        if ids:
            self.restic("forget", *ids)

    def prune(self) -> None:
        self.restic("prune", "--max-unused", "10%")

    def sound(self) -> bool:
        """Returns:
            Whether every file the index names is there and every copy finds its pieces.
        """
        try:
            self.restic("check")
        except Failure:
            return False
        return True

    def whole(self, copy_id: str) -> bool:
        """Args:
            copy_id: a copy.

        Returns:
            Whether every piece the copy needs is still there.
        """
        return WHOLE in self.restic("repair", "snapshots", "--dry-run", copy_id)


def _hash_of(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as source:
            os.posix_fadvise(source.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            while chunk := source.read(CHUNK):
                digest.update(chunk)
    except OSError as error:
        raise Failure(f"the data disk cannot read {path}: {error.strerror}; it may be about to die") from error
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

    Raises:
        Failure: when the disk gives an error.
    """
    ordered = sorted(files)
    with concurrent.futures.ThreadPoolExecutor(READERS) as pool:
        return [path for path, digest in zip(ordered, pool.map(_hash_of, ordered), strict=True) if digest != path.name]


def mend(repo: Repo, damaged: list[Path]) -> None:
    """Args:
        repo: the repository on this machine.
        damaged: its files with changed bytes. Missing files are found without being named.

    Raises:
        Failure: when a key file is damaged, which nothing here can mend, or good pieces cannot be saved now.
    """
    kinds = {path: path.relative_to(repo.address).parts[0] for path in damaged}
    if "keys" in kinds.values():
        raise Failure("the key file of the copies is damaged; take the copies of the second place")
    packs = [path for path, kind in kinds.items() if kind == "data"]
    if packs:
        salvage(repo, packs)
    for path, kind in kinds.items():
        if kind in ("index", "snapshots"):
            path.unlink()
    repo.restic("repair", "index")


def salvage(repo: Repo, packs: list[Path]) -> None:
    """Args:
        repo: the repository on this machine.
        packs: its damaged pack files; their good pieces are saved when restic can read them.

    Raises:
        Failure: when room or time is too short to save the good pieces. Every pack then stays for the next night.
    """
    if shutil.disk_usage(repo.address).free < 2 * sum(path.stat().st_size for path in packs):
        raise Failure(f"the data disk has no room to save the good pieces of {len(packs)} damaged files")
    folder = Path(repo.address) / SALVAGE
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    try:
        repo.restic("repair", "packs", *(path.name for path in packs), cwd=folder)
    except Failure:
        if repo.end is not None and time.monotonic() >= repo.end:
            raise
    finally:
        shutil.rmtree(folder)
    for path in packs:
        path.unlink(missing_ok=True)
