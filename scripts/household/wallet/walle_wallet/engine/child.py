import contextlib
import os
import pwd
import shutil
import subprocess
import time

from ..problem import NotReached, Refused
from ..safe.store import write_in

STARTS_WITHIN = 60
STOPS_WITHIN = 60
PAUSE = 0.2
LINES = "/proc/net/tcp"
LISTENS = "0A"
HERE = "0100007F"


def give(account, file):
    """Args:
        account: the user that runs the wallet programs.
        file: an open file or folder that belongs to this user from now on.
    """
    user = pwd.getpwnam(account)
    os.fchown(file, user.pw_uid, user.pw_gid)


@contextlib.contextmanager
def opened(path):
    """Args:
        path: a folder of the wallet programs. A link in its place is refused, because root would follow it.

    Returns:
        A context with the open folder.
    """
    try:
        folder = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        raise Refused(f"{path} is no folder of the wallet. I touch nothing until somebody has looked at it.") from None
    try:
        yield folder
    finally:
        os.close(folder)


def folder_for(account, path):
    """Args:
        account: the user that runs the wallet programs.
        path: a folder that only this user may open.

    Returns:
        The folder.
    """
    with contextlib.suppress(FileExistsError):
        path.mkdir(mode=0o700)
    with opened(path) as folder:
        os.fchmod(folder, 0o700)
        give(account, folder)
    return path


def hand_in(account, path, data):
    """Args:
        account: the user that runs the wallet programs.
        path: a file in a folder of this user. Only this user may read it.
        data: its content as bytes.
    """
    with opened(path.parent) as folder:
        write_in(folder, path.name, data, lambda file: give(account, file))


def take_away(path):
    """Args:
        path: a file in a folder of the wallet programs. It is gone afterwards.
    """
    with opened(path.parent) as folder, contextlib.suppress(FileNotFoundError):
        os.unlink(path.name, dir_fd=folder)


@contextlib.contextmanager
def short_lived(settings, name):
    """Args:
        settings: the settings of the wallet.
        name: the name of a folder in the memory.

    Returns:
        A context with an empty folder in the memory. It is gone at the end.
    """
    path = settings.run / name
    shutil.rmtree(path, ignore_errors=True)
    folder_for(settings.account, path)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


class Child:
    """Args:
        account: the user it runs as.
        command: the program and its arguments. They hold no secret, because every user can read them.
    """

    def __init__(self, account, command):
        user = pwd.getpwnam(account)
        self.command = [
            "setpriv",
            f"--reuid={user.pw_uid}",
            f"--regid={user.pw_gid}",
            "--clear-groups",
            "--no-new-privs",
            "--pdeathsig=KILL",
            *command,
        ]
        self.process = None

    def start(self, home, answers):
        """Args:
            home: the folder the program may use as its own.
            answers: a function that raises OSError, ValueError or Refused until the program is there.
        """
        around = {"PATH": "/usr/bin:/bin", "HOME": str(home), "LANG": "C.UTF-8"}
        self.process = subprocess.Popen(
            self.command,
            env=around,
            cwd=home,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        deadline = time.monotonic() + STARTS_WITHIN
        while time.monotonic() < deadline:
            try:
                return answers()
            except (OSError, ValueError, Refused):
                if self.process.poll() is not None:
                    break
                time.sleep(PAUSE)
        self.end()
        raise Refused("The wallet program does not start, or something else sits in its place. Nothing was paid.")

    def listens(self, port):
        """Args:
            port: a port of this box.

        Returns:
            Whether this very program waits there, and nobody else.
        """
        with open(LINES, encoding="utf-8") as lines:
            rows = [line.split() for line in lines]
        waiting = {f"socket:[{row[9]}]" for row in rows if (row[1], row[3]) == (f"{HERE}:{port:04X}", LISTENS)}
        held = set()
        for each in os.scandir(f"/proc/{self.process.pid}/fd"):
            with contextlib.suppress(FileNotFoundError):
                held.add(os.readlink(each.path))
        return bool(waiting) and waiting <= held

    def end(self):
        """Returns:
            Whether the program ended by itself and without an error. It is killed when it does not end.
        """
        try:
            return self.process.wait(timeout=STOPS_WITHIN) == 0
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            return False


def wait_until(true, limit, sentence):
    """Args:
        true: a function without arguments.
        limit: how many seconds it may take.
        sentence: what to say when it took longer.
    """
    deadline = time.monotonic() + limit
    while not true():
        if time.monotonic() > deadline:
            raise NotReached(sentence)
        time.sleep(PAUSE)
