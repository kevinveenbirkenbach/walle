import contextlib
import fcntl
import json
import os
import re
import tempfile
from datetime import UTC, datetime

NAME = "walle-guest"
GUEST = "guest"
OWNER = re.compile(r"[A-Za-z0-9_.-]+")


@contextlib.contextmanager
def alone(settings):
    settings.keep_file.parent.mkdir(parents=True, exist_ok=True)
    with open(settings.keep_file.with_suffix(".lock"), "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def put(path, text, mode=0o644):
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
            os.fsync(target.fileno())
        os.chmod(name, mode)
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise


def state_text(state, since=None):
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return json.dumps({"state": state, "since": since or now, "by": NAME})


def read_state(path):
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return content if isinstance(content, dict) else {}


def says_guest(settings):
    return read_state(settings.state).get("state") == GUEST


def announce(settings):
    if not says_guest(settings):
        put(settings.state, state_text(GUEST))


def close_ears(settings):
    settings.run_dir.mkdir(mode=0o755, parents=True, exist_ok=True)
    try:
        with open(settings.mute, "x", encoding="utf-8") as mute:
            mute.write(NAME)
    except FileExistsError:
        # The mute button came first; its file keeps its owner, so off leaves it alone.
        return


def open_ears(settings):
    if settings.mute.exists() and settings.mute.read_text(encoding="utf-8").strip() == NAME:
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
    owner = settings.mute.read_text(encoding="utf-8").strip()
    mute = owner if OWNER.fullmatch(owner) else "-"
    state = state_text(GUEST, read_state(settings.state).get("since") if says_guest(settings) else None)
    return "\n".join(
        [
            f"d {settings.run_dir} {rights} -",
            f"f {settings.mute} 0644 - - - {mute}",
            f"f {settings.state} 0644 - - - {state}",
            "",
        ]
    )
