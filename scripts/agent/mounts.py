import json
import os
import re
import subprocess
from dataclasses import dataclass

from entries import PATIENCE, PROC, below, living, read, unescape

COMPOSE_FOLDER = "com.docker.compose.project.working_dir"


class Silent(Exception):
    pass


@dataclass(frozen=True)
class Mount:
    device: bytes
    root: str
    point: str
    options: bytes


def mounts(place):
    rows = [line.split(b" ") for line in read(f"{PROC}/{place}/mountinfo").splitlines()]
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
    seen = {mount for place in ["self", *living()] for mount in mounts(place)}
    return next(filter(None, (touches(mount, path, home.device, inner) for mount in seen)), None)


def docker(*args):
    try:
        done = subprocess.run(["sudo", *PATIENCE, "docker", *args], capture_output=True, text=True, check=False)
    except FileNotFoundError as error:
        raise Silent from error
    if done.returncode != 0:
        raise Silent
    return done.stdout


def used_folders(container):
    labels = container["Config"]["Labels"] or {}
    folders = [mount["Source"] for mount in container["Mounts"] if "Source" in mount]
    return {folder for folder in [*folders, labels.get(COMPOSE_FOLDER)] if folder}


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
        return set().union(*map(used_folders, json.loads(docker("inspect", *names))))
    except (ValueError, LookupError, TypeError) as error:
        raise Silent from error
