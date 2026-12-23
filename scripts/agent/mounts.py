import json
import os
import re
import subprocess
from dataclasses import dataclass

from entries import PATIENCE, PROC, below, living, read, unescape

COMPOSE = "com.docker.compose.project."
STARTED_FROM = ("config_files", "environment_file")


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


def used_by_container(container):
    labels = container["Config"]["Labels"] or {}
    files = [labels[COMPOSE + name] or "" for name in STARTED_FROM if COMPOSE + name in labels]
    names = [
        labels.get(COMPOSE + "working_dir"),
        *files,
        *(part for text in files for part in re.split(",(?=/)", text)),
    ]
    return [mount.get("Source") for mount in container["Mounts"]] + names


def used_by_volume(volume):
    options = volume["Options"] or {}
    return [options.get("device"), *re.split("[,=:]", options.get("o") or "")]


def every(names, *inspect):
    return json.loads(docker(*inspect, *names)) if names else []


def ask_docker():
    containers = docker("ps", "--all", "--quiet", "--no-trunc").split()
    volumes = docker("volume", "ls", "--quiet").split()
    try:
        used = [used_by_container(found) for found in every(containers, "inspect")]
        used += [used_by_volume(found) for found in every(volumes, "volume", "inspect")]
        return {path for paths in used for path in paths if path and path.startswith("/")}
    except (ValueError, LookupError, TypeError) as error:
        raise Silent from error


def container_folders():
    """Returns:
        Every folder and file that a container or a volume uses or was
        started from. Stopped containers count, because they need them at
        the next start. Docker is asked twice when it has to be, because a
        container may end between two questions.

    Raises:
        Silent: docker does not answer.
    """
    try:
        return ask_docker()
    except Silent:
        return ask_docker()
