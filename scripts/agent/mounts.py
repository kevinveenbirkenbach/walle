import json
import os
import re
import subprocess
from dataclasses import dataclass

from entries import PROC, below, processes, read, unescape

COMPOSE_FOLDER = "com.docker.compose.project.working_dir"


class Silent(Exception):
    pass


@dataclass(frozen=True)
class Mount:
    device: bytes
    root: str
    point: str
    options: bytes


def mounts(pid):
    rows = [line.split(b" ") for line in read(f"{PROC}/{pid}/mountinfo").splitlines()]
    return [Mount(row[2], unescape(row[3]), unescape(row[4]), row[-1]) for row in rows]


def touches(mount, path, device, inner):
    if below(mount.point, path):
        return "holds a mounted folder"
    if mount.device == device and below(mount.root, inner):
        return "is mounted in another place"
    if any(below(unescape(word), path) for word in re.split(rb"[,=:]", mount.options)):
        return "is a part of a mounted folder"
    return None


def mounted(path):
    """Args:
        path: an entry of the temp directory.

    Returns:
        How a mount of any process touches it, or None. A container counts,
        because it sees its folders in a place of its own.
    """
    own = mounts("self")
    home = max(reversed(own), key=lambda mount: len(mount.point) if below(path, mount.point) else 0)
    inner = os.path.normpath(os.path.join(home.root, os.path.relpath(path, home.point)))
    seen = {mount for pid in ["self", *processes()] for mount in mounts(pid)}
    return next(filter(None, (touches(mount, path, home.device, inner) for mount in seen)), None)


def docker(*args):
    try:
        done = subprocess.run(["sudo", "docker", *args], capture_output=True, text=True, check=False)
    except FileNotFoundError as error:
        raise Silent from error
    if done.returncode != 0:
        raise Silent
    return done.stdout


def container_folders():
    """Returns:
        Every folder that a container uses or was started from. Stopped
        containers count, because they need their folders at the next start.

    Raises:
        Silent: docker does not answer.
    """
    names = docker("ps", "--all", "--quiet", "--no-trunc").split()
    if not names:
        return set()
    try:
        found = json.loads(docker("inspect", *names))
        folders = {mount["Source"] for container in found for mount in container["Mounts"] if "Source" in mount}
        labels = [container["Config"]["Labels"] or {} for container in found]
    except (ValueError, LookupError, TypeError) as error:
        raise Silent from error
    return {folder for folder in folders | {label.get(COMPOSE_FOLDER) for label in labels} if folder}
