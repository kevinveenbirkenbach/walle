import json
import os

from failure import Failure
from media_check import check_sound, check_video, probe
from name_list import read_names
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
from seal import need_same, need_sealed, sums
from text_check import check_private


def files_of(run):
    """Args:
        run: the open run.

    Returns:
        Paths of the text, the sound, the picture, the video and any facts.

    Raises:
        Failure: a result is missing or empty, or a file does not belong here.
    """
    paths = [product(run, suffix) for suffix in (TEXT, SOUND, PICTURE, VIDEO)]
    if os.path.lexists(run.facts):
        paths.append(run.facts)
    for path in paths:
        need_file(path)
    own = {run.scratch, run.marker, run.seal, run.manifest}
    strangers = set(run.folder.iterdir()) - own - set(paths)
    if strangers:
        raise Failure(
            f"The run folder {run.folder} holds {len(strangers)} files "
            f"that do not belong to the night."
        )
    return paths


def passed(run, paths, names):
    """Args:
        run: the open run.
        paths: paths from files_of.
        names: path of the private name list, one name per line.

    Returns:
        The sha256 of each file that may go to the cloud, by its name.

    Raises:
        Failure: a result was changed or the facts hold private data.
    """
    patterns = read_names(names)
    record = need_sealed(run, [path for path in paths if path != run.facts])
    if run.facts in paths:
        record |= sums([run.facts])
        check_private(run.facts, "facts file", patterns)
    return record


def check(run, names, limits):
    """Args:
        run: the open run.
        names: path of the private name list, one name per line.
        limits: shortest and longest allowed length of the sound in seconds.

    Returns:
        The lengths of the sound and the video, and the sha256 of each file.

    Raises:
        Failure: a result breaks a rule; its video is then removed.
    """
    try:
        run.manifest.unlink(missing_ok=True)
        paths = files_of(run)
        record = passed(run, paths, names)
        sound = check_sound(probe(product(run, SOUND)), limits)
        video = check_video(probe(product(run, VIDEO)), sound)
        need_same(record, paths)
        return sound, video, record
    except Failure:
        discard(run, [VIDEO])
        raise


def write_manifest(run, names, limits):
    """Args:
        run: the open run.
        names: path of the private name list, one name per line.
        limits: shortest and longest allowed length of the sound in seconds.

    Returns:
        Path of the manifest.

    Raises:
        Failure: a result breaks a rule; its video is then removed.
    """
    _sound, _video, record = check(run, names, limits)
    files = {
        path.name: {"bytes": path.stat().st_size, "sha256": record[path.name]}
        for path in sorted(files_of(run))
    }
    title = read_file(transcript(run)).split("\n")[0].strip()
    content = {"date": run.day, "title": title, "files": files}
    text = json.dumps(content, indent=2, ensure_ascii=False) + "\n"
    return place(run, run.manifest.name, text)
