import contextlib
import fcntl
import json
import os

from ..problem import Refused


def write_whole(path, data, mode):
    """Args:
        path: the file that is replaced in one go.
        data: its new content as bytes.
        mode: who may read it.
    """
    folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        write_in(folder, path.name, data, lambda file: os.fchmod(file, mode))
    finally:
        os.close(folder)


def write_in(folder, name, data, finish):
    """Args:
        folder: an open folder. Nobody can put another one in its place meanwhile.
        name: the file in it that is replaced in one go.
        data: its new content as bytes.
        finish: a function that sets the rights of the open file.
    """
    fresh = f"{name}.new"
    with contextlib.suppress(FileNotFoundError):
        os.unlink(fresh, dir_fd=folder)
    with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=folder), "wb") as out:
        finish(out.fileno())
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.replace(fresh, name, src_dir_fd=folder, dst_dir_fd=folder)
    os.fsync(folder)


def write_json(path, value):
    write_whole(path, json.dumps(value, indent=1).encode(), 0o600)


def read_json(path):
    """Args:
        path: a file of the wallet.

    Returns:
        What it holds, or None when it is not there.
    """
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError:
        raise Refused(f"{path.name} is damaged. I touch nothing until somebody has looked at it.") from None


@contextlib.contextmanager
def alone(folder):
    """Args:
        folder: the folder of the wallet.

    Returns:
        A context for one run of the wallet. A second run waits until the first one is through.
    """
    with open(folder / "lock", "w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield
