from __future__ import annotations

import base64
import contextlib
import json
import os
from pathlib import Path

from .run import Failure, call

POOLS = Path("/var/lib/incus/storage-pools")
FROZEN = "walle-backup"
QUICK = 60
OWNER = "volatile.last_state.idmap"


class Box:
    def __init__(self, name: str, project: str):
        self.name = name
        self.project = project

    def incus(self, *args: str, stdin: bytes | None = None, timeout: float | None = None) -> str:
        return call(["incus", *args], stdin=stdin, env={"INCUS_PROJECT": self.project}, timeout=timeout)

    def query(self, tail: str = "") -> dict:
        path = f"/1.0/instances/{self.name}{tail}?project={self.project}"
        return json.loads(call(["incus", "query", path], timeout=QUICK))

    def exists(self) -> bool:
        listed = call(["incus", "query", f"/1.0/instances?project={self.project}"], timeout=QUICK)
        return f"/1.0/instances/{self.name}" in {path.split("?")[0] for path in json.loads(listed)}

    def setting(self, name: str) -> str:
        return self.incus("config", "get", self.name, name, timeout=QUICK).strip()

    def running(self) -> bool:
        return self.query()["status"] == "Running"

    def pool(self) -> str:
        """Returns:
            The storage pool of the box.

        Raises:
            Failure: when the box is a virtual machine or the pool is no btrfs pool.
        """
        state = self.query()
        if state["type"] != "container":
            raise Failure(f"{self.name} is a {state['type']}; the copies can only read a container")
        name = state["expanded_devices"]["root"]["pool"]
        driver = json.loads(call(["incus", "query", f"/1.0/storage-pools/{name}"], timeout=QUICK))["driver"]
        if driver != "btrfs":
            raise Failure(f"the storage pool {name} uses {driver}; the copies need btrfs")
        return name

    def _place(self, kind: str) -> Path:
        prefix = "" if self.project == "default" else f"{self.project}_"
        return POOLS / self.pool() / kind / f"{prefix}{self.name}"

    def root(self) -> Path:
        return self._place("containers") / "rootfs"

    def attached(self) -> list[str]:
        """Returns:
            Where the box sees disks other than its own. No copy holds them.
        """
        disks = [disk for disk in self.query()["expanded_devices"].values() if disk["type"] == "disk"]
        return sorted(disk["path"] for disk in disks if disk["path"] != "/")

    def shut_out(self, folder: Path) -> None:
        """Args:
            folder: the folder of the copies.

        Raises:
            Failure: when a disk of the box leads to that folder, so that walle could delete the copies.
        """
        disks = [disk for disk in self.query()["expanded_devices"].values() if disk["type"] == "disk"]
        sources = [Path(disk["source"]).resolve() for disk in disks if "source" in disk and disk["source"][:1] == "/"]
        place = folder.resolve()
        for source in sources:
            if place.is_relative_to(source) or source.is_relative_to(place):
                raise Failure(f"{self.name} sees {source}, so walle could delete the copies in {folder}; take it away")

    def owners(self) -> str:
        """Returns:
            The owner map of the files on the disk.

        Raises:
            Failure: when the box never ran, because Incus notes the map at the first start.
        """
        noted = self.query()["config"]
        if OWNER not in noted:
            raise Failure(f"{self.name} never ran, so nobody knows whom its files belong to; start it once")
        return noted[OWNER]

    def read(self, path: str, most: int) -> str:
        """Args:
            path: a file inside the box, which is stopped.
            most: the most bytes to read.

        Returns:
            Its content, empty when it is not there.

        Raises:
            OSError: when a link stands in the way.
        """
        place = os.open(self.root(), os.O_RDONLY | os.O_DIRECTORY)
        try:
            for part in Path(path).parts[1:]:
                # Exception: a link made in the box would lead to a file of the Pi, and a pipe would never answer.
                inner = os.open(part, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=place)
                os.close(place)
                place = inner
            return os.pread(place, most, 0).decode(errors="replace")
        except FileNotFoundError:
            return ""
        finally:
            os.close(place)

    def clear(self) -> Path:
        """Returns:
            The path of the root folder, which is gone now with everything in it.
        """
        root = self.root()
        # Exception: root in the box can make read-only subvolumes, and nobody can delete a file in those.
        own = ("-execdir", "btrfs", "property", "set", "-f", "-ts", "{}", "ro", "false", ";")
        call(["find", str(root), "-type", "d", "-inum", "256", *own])
        call(["rm", "-rf", "--", str(root)])
        return root

    def saved(self, snapshot: str) -> Path:
        return self._place("containers-snapshots") / snapshot / "rootfs"

    def disk(self) -> Path:
        return POOLS / self.pool()

    def snapshots(self) -> list[str]:
        paths = json.loads(call(["incus", "query", f"/1.0/instances/{self.name}/snapshots?project={self.project}"]))
        return [path.split("?")[0].rsplit("/", 1)[1] for path in paths]

    def drop_snapshot(self, name: str) -> None:
        if name in self.snapshots():
            self.incus("snapshot", "delete", self.name, name)

    @contextlib.contextmanager
    def frozen(self):
        """Returns:
            The root folder of the box as it was at one moment, and the owner map of its files.
        """
        self.drop_snapshot(FROZEN)
        self.incus("snapshot", "create", self.name, FROZEN)
        try:
            yield self.saved(FROZEN), self.owners()
        finally:
            self.drop_snapshot(FROZEN)

    def run(self, *args: str, timeout: float, stdin: bytes | None = None) -> str:
        """Args:
            args: a command inside the box.
            timeout: seconds after which it is stopped.
            stdin: what it reads.

        Returns:
            What it prints.
        """
        return self.incus("exec", self.name, "-T", "--", *args, stdin=stdin, timeout=timeout)


def pack_owners(owners: str) -> str:
    return base64.urlsafe_b64encode(owners.encode()).decode()


def unpack_owners(text: str) -> str:
    return base64.urlsafe_b64decode(text.encode()).decode()
