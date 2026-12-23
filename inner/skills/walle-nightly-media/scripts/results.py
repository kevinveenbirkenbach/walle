import json
import os

from failure import Failure
from media_check import check_sound, check_video, probe
from run_folder import (
    PICTURE,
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
from seal import need_sealed, sha256
from text_check import check_private


def files_of(run):
    """Args:
        run: the open run.

    Returns:
        Paths of the text, the sound, the picture and the video.

    Raises:
        Failure: a result is missing or empty, or a file does not belong here.
    """
    paths = [product(run, suffix) for suffix in (TEXT, SOUND, PICTURE, VIDEO)]
    for path in paths:
        need_file(path)
    own = {run.scratch, run.marker, run.seal, run.manifest, run.facts}
    strangers = {path for path in run.folder.iterdir()} - own - set(paths)
    if strangers:
        raise Failure(f"The file {min(strangers)} does not belong to the night.")
    return paths


def check(run, names, limits):
    """Args:
        run: the open run.
        names: patterns from read_names.
        limits: shortest and longest allowed length of the sound in seconds.

    Returns:
        The lengths of the sound and the video in seconds.

    Raises:
        Failure: a result breaks a rule; its video is then removed.
    """
    try:
        run.manifest.unlink(missing_ok=True)
        need_sealed(run, files_of(run))
        if os.path.lexists(run.facts):
            check_private(run.facts, "facts file", names)
        sound = check_sound(probe(product(run, SOUND)), limits)
        return sound, check_video(probe(product(run, VIDEO)), sound)
    except Failure:
        discard(run, [VIDEO])
        raise


def write_manifest(run, names, limits):
    """Args:
        run: the open run.
        names: patterns from read_names.
        limits: shortest and longest allowed length of the sound in seconds.

    Returns:
        Path of the manifest.

    Raises:
        Failure: a result breaks a rule; its video is then removed.
    """
    check(run, names, limits)
    facts = [run.facts] if run.facts.exists() else []
    files = {
        path.name: {"bytes": path.stat().st_size, "sha256": sha256(path)}
        for path in sorted([*files_of(run), *facts])
    }
    title = read_file(transcript(run)).split("\n")[0].strip()
    content = {"date": run.day, "title": title, "files": files}
    text = json.dumps(content, indent=2, ensure_ascii=False) + "\n"
    return place(run, run.manifest.name, text)
