import hashlib
import json

from failure import Failure
from media_check import check_sound, check_video, probe
from run_folder import (
    PICTURE,
    SCRATCH,
    SOUND,
    TEXT,
    VIDEO,
    discard,
    need_file,
    place,
    product,
    read_file,
    transcript,
)


def files_of(run):
    """Args:
        run: the open run.

    Returns:
        Paths of all results of the run, without the manifest.

    Raises:
        Failure: a result is missing or empty, or a name does not carry the day.
    """
    for suffix in (TEXT, SOUND, PICTURE, VIDEO):
        need_file(product(run, suffix))
    paths = {path for path in run.folder.iterdir() if path.name != SCRATCH}
    for path in sorted(paths):
        if not path.name.startswith(f"{run.day}-"):
            raise Failure(f"The name of {path} does not begin with {run.day}.")
        need_file(path)
    return sorted(paths - {run.manifest})


def check(run, limits):
    """Args:
        run: the open run.
        limits: shortest and longest allowed length of the sound in seconds.

    Returns:
        The lengths of the sound and the video in seconds.

    Raises:
        Failure: a result breaks a rule; its video is then removed.
    """
    try:
        run.manifest.unlink(missing_ok=True)
        files_of(run)
        sound = check_sound(probe(product(run, SOUND)), limits)
        return sound, check_video(probe(product(run, VIDEO)), sound)
    except Failure:
        discard(run, [VIDEO])
        raise


def sha256(path):
    """Args:
        path: path of a file.

    Returns:
        Its sha256 in hex digits.
    """
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_manifest(run, limits):
    """Args:
        run: the open run.
        limits: shortest and longest allowed length of the sound in seconds.

    Returns:
        Path of the manifest.

    Raises:
        Failure: a result breaks a rule; its video is then removed.
    """
    check(run, limits)
    files = {
        path.name: {"bytes": path.stat().st_size, "sha256": sha256(path)}
        for path in files_of(run)
    }
    title = read_file(transcript(run)).split("\n")[0].strip()
    content = {"date": run.day, "title": title, "files": files}
    text = json.dumps(content, indent=2, ensure_ascii=False) + "\n"
    return place(run, run.manifest.name, text)
