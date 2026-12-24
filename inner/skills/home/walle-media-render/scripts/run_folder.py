import os
import re
import shlex
import shutil
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from uuid import uuid4

from failure import Failure

SCRATCH = "scratch"
MARKER = ".run"
SEAL = ".sealed"
STALE_SECONDS = 2 * 60 * 60
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
LANGUAGE = "en"
TEXT, SOUND, PICTURE, VIDEO = ".md", ".ogg", ".png", ".mp4"
MANIFEST = "manifest.json"
FACTS = "facts.txt"


@dataclass(frozen=True)
class Run:
    folder: Path
    day: str

    @property
    def scratch(self):
        return self.folder / SCRATCH

    @property
    def marker(self):
        return self.folder / MARKER

    @property
    def seal(self):
        return self.folder / SEAL

    @property
    def facts(self):
        return self.folder / f"{self.day}-{FACTS}"

    @property
    def manifest(self):
        return self.folder / f"{self.day}-{MANIFEST}"


def completed_day(value, now):
    """Args:
        value: the day as YYYY-MM-DD.
        now: the current time, aware of its time zone UTC.

    Returns:
        The same day, when it is over.

    Raises:
        Failure: the value is no day or the day is not over.
    """
    try:
        day = date.fromisoformat(value)
    except ValueError:
        day = None
    if day is None or day.isoformat() != value:
        raise Failure(f"The date {value!r} is not a day written as YYYY-MM-DD.")
    if day >= now.date():
        raise Failure(f"The day {value} is not over yet in UTC.")
    return value


def beside(folder, kind):
    """Args:
        folder: path of a run folder.
        kind: "new" for a run in the making, "old" for one to be removed.

    Returns:
        An unused hidden path next to the run folder.
    """
    return folder.with_name(f".{folder.name}-{kind}-{uuid4().hex}")


def leftovers(folder):
    """Args:
        folder: path of a run folder.

    Returns:
        Hidden folders next to it that a stopped clear or start left behind.
    """
    name = re.compile(rf"\.{re.escape(folder.name)}-(new|old)-[0-9a-f]{{32}}")
    found = []
    for path in folder.parent.iterdir():
        hit = name.fullmatch(path.name)
        if hit and path.is_dir() and not path.is_symlink():
            age = time.time() - path.stat().st_mtime
            if hit[1] == "old" or age > STALE_SECONDS:
                found.append(path)
    return found


def create(folder, day, now):
    """Args:
        folder: path of the run folder, which must not exist yet.
        day: the day of the run.
        now: the current time, aware of its time zone UTC.

    Returns:
        The new run.

    Raises:
        Failure: another run is open or the folder cannot be made.
    """
    folder = Path(folder).absolute()
    if not folder.parent.is_dir():
        raise Failure(f"The folder {folder.parent} for the run is missing.")
    for path in leftovers(folder):
        shutil.rmtree(path)
    staging = beside(folder, "new")
    staging.mkdir(mode=0o700)
    try:
        (staging / SCRATCH).mkdir()
        (staging / MARKER).write_text(day, encoding="utf-8")
        os.rename(staging, folder)
    except OSError as error:
        shutil.rmtree(staging)
        if os.path.lexists(folder):
            raise Failure(describe_open(folder, now)) from error
        raise
    return Run(folder, day)


def describe_open(folder, now):
    """Args:
        folder: path of the run folder that is in the way.
        now: the current time, aware of its time zone UTC.

    Returns:
        One sentence with the age of the run and the way to clear it.

    Raises:
        Failure: the path is not a run folder.
    """
    started = marker_of(folder).stat().st_mtime
    minutes = max(0, int((now.timestamp() - started) // 60))
    age = f"{minutes // 60} hours and {minutes % 60} minutes"
    program = Path(__file__).with_name("nightly.py")
    command = shlex.join(["python3", str(program), "clear", "--run", str(folder)])
    return f"The run in {folder} is still open and {age} old, clear it with: {command}"


def marker_of(folder):
    """Args:
        folder: path of a run folder.

    Returns:
        Path of the file that makes it a run folder and holds its day.

    Raises:
        Failure: the path is not a run folder.
    """
    marker = folder / MARKER
    if folder.is_symlink() or not marker.is_file():
        raise Failure(f"The path {folder} is not an open run folder.")
    return marker


def clear(folder):
    """Args:
        folder: path of the run folder to remove with everything in it.

    Returns:
        The absolute path of the removed folder.

    Raises:
        Failure: the path is not a run folder.
    """
    folder = Path(folder).absolute()
    if os.path.lexists(folder) or not leftovers(folder):
        marker_of(folder)
        os.rename(folder, beside(folder, "old"))
    for path in leftovers(folder):
        shutil.rmtree(path)
    return folder


def load(folder):
    """Args:
        folder: path of an open run folder.

    Returns:
        The run.

    Raises:
        Failure: the path is not a run folder.
    """
    folder = Path(folder).absolute()
    day = read_file(marker_of(folder))
    if not DAY.fullmatch(day):
        raise Failure(f"The run in {folder} does not know its day, start it again.")
    return Run(folder, day)


def transcript(run):
    """Args:
        run: the open run.

    Returns:
        Path of the transcript of the run.

    Raises:
        Failure: there is not exactly one transcript.
    """
    found = sorted(run.folder.glob(f"{run.day}-*-{LANGUAGE}{TEXT}"))
    if len(found) != 1:
        raise Failure(
            f"The run folder {run.folder} holds {len(found)} transcripts "
            f"instead of one, run the step text first."
        )
    return found[0]


def product(run, suffix):
    """Args:
        run: the open run.
        suffix: ending of the wanted file, with its dot.

    Returns:
        Path of the file that belongs to the transcript.

    Raises:
        Failure: there is not exactly one transcript.
    """
    return transcript(run).with_suffix(suffix)


def need_file(path):
    """Args:
        path: path of a file that must exist and hold something.

    Returns:
        The same path.

    Raises:
        Failure: the file is missing or empty.
    """
    path = Path(path)
    if not path.is_file():
        raise Failure(f"The file {path} is missing.")
    if path.stat().st_size == 0:
        raise Failure(f"The file {path} is empty.")
    return path


def read_file(path):
    """Args:
        path: path of a text file in UTF-8.

    Returns:
        Its text.

    Raises:
        Failure: the file is missing, empty or not UTF-8.
    """
    try:
        return need_file(path).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise Failure(f"The file {path} holds no UTF-8 text.") from error


def discard(run, suffixes):
    run.manifest.unlink(missing_ok=True)
    for suffix in suffixes:
        for path in run.folder.glob(f"{run.day}-*-{LANGUAGE}{suffix}"):
            path.unlink()


def place(run, name, text):
    """Args:
        run: the open run.
        name: name of the new file in the run folder.
        text: content of the file.

    Returns:
        Path of the finished file.
    """
    draft = run.scratch / name
    draft.write_text(text, encoding="utf-8", newline="\n")
    return draft.replace(run.folder / name)
