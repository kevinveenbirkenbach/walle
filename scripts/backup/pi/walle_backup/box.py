from __future__ import annotations

import base64
import contextlib
import json
from pathlib import Path

from .run import Failure, call

POOLS = Path("/var/lib/incus/storage-pools")
FROZEN = "walle-backup"
QUICK = 60
PLAIN = "[]"


class Box:
    def __init__(self, name: str, project: str):
        self.name = name
        self.project = project

    def incus(self, *args: str, stdin: bytes | None = None, timeout: float | None = None) -> str:
        return call(["incus", *args, "--project", self.project], stdin=stdin, timeout=timeout)

    def query(self, tail: str = "") -> dict:
        path = f"/1.0/instances/{self.name}{tail}?project={self.project}"
        return json.loads(call(["incus", "query", path], timeout=QUICK))

    def exists(self) -> bool:
        listed = call(["incus", "query", f"/1.0/instances?project={self.project}"], timeout=QUICK)
        return f"/1.0/instances/{self.name}" in {path.split("?")[0] for path in json.loads(listed)}

    def running(self) -> bool:
        return self.query()["status"] == "Running"

    def pool(self) -> str:
        """Returns:
            The storage pool of the box.

        Raises:
            Failure: when the pool is no btrfs pool.
        """
        name = self.query()["expanded_devices"]["root"]["pool"]
        driver = json.loads(call(["incus", "query", f"/1.0/storage-pools/{name}"], timeout=QUICK))["driver"]
        if driver != "btrfs":
            raise Failure(f"the storage pool {name} uses {driver}; the copies need btrfs")
        return name

    def _place(self, kind: str) -> Path:
        prefix = "" if self.project == "default" else f"{self.project}_"
        return POOLS / self.pool() / kind / f"{prefix}{self.name}"

    def root(self) -> Path:
        return self._place("containers") / "rootfs"

    def used(self) -> int:
        """Returns:
            The bytes the box uses on its disk.

        Raises:
            Failure: when Incus does not know them.
        """
        usage = ((self.query("/state").get("disk") or {}).get("root") or {}).get("usage")
        if not usage:
            raise Failure(f"Incus does not say how much space {self.name} uses")
        return int(usage)

    def snapshots(self) -> list[str]:
        paths = json.loads(call(["incus", "query", f"/1.0/instances/{self.name}/snapshots?project={self.project}"]))
        return [path.split("?")[0].rsplit("/", 1)[1] for path in paths]

    def drop_snapshot(self, name: str) -> None:
        if name in self.snapshots():
            self.incus("snapshot", "delete", self.name, name)

    @contextlib.contextmanager
    def frozen(self):
        """Yields:
            The root folder of the box as it was at one moment, and the owner map of its files.
        """
        self.drop_snapshot(FROZEN)
        self.incus("snapshot", "create", self.name, FROZEN)
        try:
            owners = self.query()["config"].get("volatile.last_state.idmap", PLAIN)
            yield self._place("containers-snapshots") / FROZEN / "rootfs", owners
        finally:
            self.drop_snapshot(FROZEN)

    def run(self, *args: str, stdin: bytes | None = None, timeout: float = QUICK) -> str:
        """Args:
            args: a command inside the box.
            stdin: what it reads.
            timeout: seconds after which it is stopped.

        Returns:
            What it prints.
        """
        return self.incus("exec", self.name, "-T", "--", *args, stdin=stdin, timeout=timeout)


def pack_owners(owners: str) -> str:
    return base64.urlsafe_b64encode(owners.encode()).decode()


def unpack_owners(text: str) -> str:
    return base64.urlsafe_b64decode(text.encode()).decode()
