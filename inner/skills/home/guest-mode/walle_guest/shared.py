import contextlib
import fcntl
import json
import os
import re
import stat
import tempfile
from datetime import UTC, datetime

NAME = "walle-guest"
GUEST = "guest"
READABLE = 0o644
SHARED = 0o664
OWNER = re.compile(r"[A-Za-z0-9_.-]+")
SINCE = re.compile(r"[0-9TZ:.+-]+")
MAX_BYTES = 4096


@contextlib.contextmanager
def alone(settings):
    settings.keep_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(settings.keep_file.with_suffix(".lock"), "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def put(path, text, mode):
    """
    Args:
        path: file to write; it is replaced in one step.
        text: its content.
        mode: its rights.
    """
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with open(handle, "w", encoding="utf-8") as target:
            target.write(text)
            target.flush()
            # Exception: others may write in this folder and put a link in place of the name, so the rights go to the open file.
            os.fchmod(target.fileno(), mode)
            os.fsync(target.fileno())
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise


def now():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def state_text(state, since):
    return json.dumps({"state": state, "since": since, "by": NAME})


def read(path):
    """
    Args:
        path: a file in the folder other services write to as well.

    Returns:
        Its first bytes as text, empty when it is no plain file.
    """
    try:
        # Exception: anything can lie here, also a folder, a pipe or a link to a file only root may read.
        with open(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
            plain = stat.S_ISREG(os.fstat(source.fileno()).st_mode)
            return source.read(MAX_BYTES).decode("utf-8", "replace") if plain else ""
    except OSError:
        return ""


def read_state(path):
    try:
        content = json.loads(read(path))
    except (ValueError, RecursionError):
        return {}
    return content if isinstance(content, dict) else {}


def says_guest(settings):
    return read_state(settings.state).get("state") == GUEST


def on_since(settings):
    since = read_state(settings.state).get("since")
    return since if says_guest(settings) and isinstance(since, str) and SINCE.fullmatch(since) else now()


def writer(settings):
    name = read_state(settings.state).get("by")
    return name if isinstance(name, str) and OWNER.fullmatch(name) else "another service"


def announce(settings):
    if not says_guest(settings):
        put(settings.state, state_text(GUEST, now()), READABLE)


def close_ears(settings):
    settings.run_dir.mkdir(mode=0o755, parents=True, exist_ok=True)
    try:
        with open(settings.mute, "x", encoding="utf-8") as mute:
            os.fchmod(mute.fileno(), SHARED)
            mute.write(NAME)
    except FileExistsError:
        # Exception: the mute button came first; its file keeps its owner, so off leaves it alone.
        return


def open_ears(settings):
    if read(settings.mute).strip() == NAME:
        settings.mute.unlink()


def boot_rule(settings):
    """
    Args:
        settings: the Settings; the folder and the mute file must be there already.

    Returns:
        The systemd-tmpfiles rule that makes the same files again after a restart.
    """
    folder = settings.run_dir.stat()
    rights = f"{folder.st_mode & 0o7777:04o} {folder.st_uid} {folder.st_gid}"
    owner = read(settings.mute).strip()
    mute = owner if OWNER.fullmatch(owner) else "-"
    state = state_text(GUEST, on_since(settings))
    return "\n".join(
        [
            f"d {settings.run_dir} {rights} -",
            f"f {settings.mute} {SHARED:04o} - - - {mute}",
            f"f {settings.state} {READABLE:04o} - - - {state}",
            "",
        ]
    )
