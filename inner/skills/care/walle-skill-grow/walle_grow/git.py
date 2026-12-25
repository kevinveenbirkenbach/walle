import contextlib
import os
import re
import resource
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass

COMMIT = re.compile(r"[0-9a-f]{40}")
MOST_BYTES = 32 * 1024 * 1024
LAST_WORDS = 4096
NO = 1
TOO_MUCH = 1000
REASONS = ("fatal:", "error:", " ! ")
MOST_MEMORY = 384 * 1024 * 1024
LARGEST_PACK = 256 * 1024 * 1024
MANY_PACKS = 50
PACKED = {
    "GIT_CONFIG_COUNT": "3",
    "GIT_CONFIG_KEY_0": "fetch.unpackLimit",
    "GIT_CONFIG_VALUE_0": "1",
    "GIT_CONFIG_KEY_1": "gc.auto",
    "GIT_CONFIG_VALUE_1": "0",
    "GIT_CONFIG_KEY_2": "maintenance.auto",
    "GIT_CONFIG_VALUE_2": "false",
}
CALM = {
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_NO_REPLACE_OBJECTS": "1",
    "GIT_HTTP_LOW_SPEED_LIMIT": "1000",
    "GIT_HTTP_LOW_SPEED_TIME": "30",
    "LC_ALL": "C",
}


class GitError(Exception):
    pass


class SaidNo(GitError):
    pass


class TooMuch(GitError):
    pass


class Unanswered(Exception):
    pass


class TooLarge(Unanswered):
    pass


@dataclass(frozen=True)
class Limit:
    """Args:
        seconds: time after which a program is stopped.
        most: bytes it may write.
    """

    seconds: float
    most: int


NETWORK = Limit(600, MOST_BYTES)
WORK = Limit(120, MOST_BYTES)
FOREIGN = Limit(120, 1024 * 1024)
USUAL = {"given": b"", "extra": {}, "limit": WORK}


def modest():
    """Returns:
        Nothing; from now on this process and what it starts can neither fill the memory nor the disk of a small computer.
    """
    resource.setrlimit(resource.RLIMIT_DATA, (MOST_MEMORY, MOST_MEMORY))
    resource.setrlimit(resource.RLIMIT_FSIZE, (LARGEST_PACK, LARGEST_PACK))


def brief():
    """Returns:
        Nothing; from now on no file this process writes, also not its complaints, grows larger than an answer may be.
    """
    resource.setrlimit(resource.RLIMIT_FSIZE, (MOST_BYTES, MOST_BYTES))


def run(command, given, around, limit, before):
    """Args:
        command: a program with its arguments.
        given: bytes it reads.
        around: its environment.
        limit: how long it may run and how much it may write.
        before: called in its process before it starts, or None.

    Returns:
        Its status, what it wrote and the end of what it complained about. A program that writes more than fits into
        the memory of a small computer is stopped, and then its status is not 0.
    """
    with tempfile.TemporaryFile() as inlet, tempfile.TemporaryFile() as complaints:
        inlet.write(given)
        inlet.seek(0)
        streams = {"stdin": inlet, "stdout": subprocess.PIPE, "stderr": complaints}
        with subprocess.Popen(command, **streams, env=around, start_new_session=True, preexec_fn=before) as process:
            clock = threading.Timer(limit.seconds, stop, [process])
            clock.start()
            try:
                said = process.stdout.read(limit.most + 1)
                if len(said) > limit.most:
                    stop(process)
                process.wait()
            except BaseException:
                stop(process)
                raise
            finally:
                clock.cancel()
        complaints.seek(max(0, complaints.seek(0, os.SEEK_END) - LAST_WORDS))
        status = process.returncode if len(said) <= limit.most else TOO_MUCH
        return status, said, complaints.read().decode("utf-8", errors="replace").strip()


def stop(process):
    """Args:
        process: a program that leads a group of its own; the group ends with it.
    """
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)


def reason_of(complaint):
    """Args:
        complaint: what git complained about.

    Returns:
        The first line that names a reason, because the last ones are most often advice.
    """
    lines = [line for line in complaint.splitlines() if line.strip()]
    return next((line.strip() for line in lines if line.startswith(REASONS)), "".join(lines[:1]))


def surroundings(extra):
    """Args:
        extra: variables for this one call.

    Returns:
        An environment in which git reads no settings of the machine, so that it does the same on every computer.
    """
    own = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    return own | CALM | extra


class Git:
    def __init__(self, folder):
        """Args:
            folder: bare repository; made when it is missing.
        """
        self.folder = folder
        self.begin()

    def begin(self):
        """Returns:
            Nothing; the repository is there, also when it was cut off while a new one took its place, and no lock in it
            that a killed git left behind.
        """
        old = self.folder.with_name(f"{self.folder.name}.old")
        if old.exists() and not self.folder.exists():
            old.rename(self.folder)
        for lock in [*self.folder.rglob("*.lock")]:
            with contextlib.suppress(FileNotFoundError):
                if not 0 <= time.time() - lock.stat().st_mtime <= NETWORK.seconds:
                    lock.unlink()
        if not (self.folder / "HEAD").is_file():
            self.folder.mkdir(parents=True, exist_ok=True)
            self.call(["init", "--quiet", "--bare", "--initial-branch=main", str(self.folder)], b"", {}, WORK)

    def renew(self, address, wanted):
        """Args:
            address: repository to read from.
            wanted: name there to name here; afterwards nothing else is here.

        Raises:
            Unanswered: the repository did not answer, and everything stays as it was.
        """
        fresh, old = (self.folder.with_name(f"{self.folder.name}.{end}") for end in ("new", "old"))
        for left in (fresh, old):
            shutil.rmtree(left, ignore_errors=True)
        Git(fresh).fetch(address, wanted)
        self.folder.rename(old)
        fresh.rename(self.folder)
        shutil.rmtree(old)

    def call(self, words, given, extra, limit):
        """Args:
            words: arguments of git.
            given: bytes it reads.
            extra: variables for this one call.
            limit: how long it may run and how much it may write.

        Returns:
            The bytes it wrote.

        Raises:
            SaidNo: it said no.
            TooMuch: it wrote too much.
            GitError: it failed, was killed or ran too long, so nobody knows the answer.
        """
        command = ["git", f"--git-dir={self.folder}", *words]
        if words[0] == "init":
            command = ["git", *words]
        try:
            status, said, complaint = run(command, given, surroundings(extra), limit, modest)
        except OSError as error:
            raise GitError(f"git {words[0]}: {error}") from error
        if status != 0:
            clear = {NO: SaidNo, TOO_MUCH: TooMuch}
            raise (clear[status] if status in clear else GitError)(f"git {words[0]} ended with status {status}: {reason_of(complaint)}") from GitError(complaint)
        return said

    def raw(self, *words, **more):
        """Args:
            words: arguments of git.
            more: what call takes beside them, where it is not as usual.

        Returns:
            The bytes it wrote.
        """
        return self.call(words, **(USUAL | more))

    def text(self, *words, **more):
        """Args:
            words: arguments of git.
            more: what raw takes beside them.

        Returns:
            What it wrote, without the line break at the end.
        """
        return self.raw(*words, **more).decode("utf-8", errors="replace").rstrip("\n")

    def named(self, name):
        """Args:
            name: a place in a commit, or a commit with ^{commit} behind it.

        Returns:
            The name git gives what lies there, or "" when nothing does.
        """
        try:
            return self.text("rev-parse", "--verify", "--quiet", name)
        except SaidNo:
            return ""

    def refs(self, below):
        """Args:
            below: where the names begin.

        Returns:
            The commit it holds for each name.
        """
        rows = self.text("for-each-ref", "--format=%(refname) %(objectname)", below).splitlines()
        return dict(row.split(" ") for row in rows)

    def fetch(self, address, wanted):
        """Args:
            address: repository to read from.
            wanted: name there to name here.
        """
        self.fetch_within(NETWORK, address, wanted)

    def fetch_within(self, limit, address, wanted):
        """Args:
            limit: how long it may take and how much git may say.
            address: repository to read from.
            wanted: name there to name here.

        Raises:
            TooLarge: it sent much and still not everything came, or it takes too much memory to unpack.
            Unanswered: the repository did not answer.
        """
        pairs = [f"+{there}:{here}" for there, here in wanted.items()]
        try:
            self.call(["fetch", "--quiet", "--no-tags", "--prune", address, *pairs], b"", PACKED, limit)
        except GitError as error:
            is_large = self.clean() >= LARGEST_PACK // 8 or "ut of memory" in str(error.__cause__)
            raise (TooLarge if is_large else Unanswered)(str(error)) from error

    def clean(self):
        """Returns:
            The bytes of the largest file that was cut off, or 0. All of them are gone now.
        """
        torn = [(each.stat().st_size, each) for each in self.folder.glob("objects/pack/*tmp[_-]*")]
        for _, each in torn:
            each.unlink()
        return max((size for size, _ in torn), default=0)

    def tidy(self):
        """Returns:
            Nothing; what was cut off is gone, and many small packs become a few.
        """
        self.clean()
        if len([*self.folder.glob("objects/pack/*.pack")]) > MANY_PACKS:
            with contextlib.suppress(GitError):
                self.raw("repack", "--geometric=2", "-d", "-q")

    def weight(self):
        """Returns:
            The bytes its files take on the disk.
        """
        return sum(each.stat().st_size for each in self.folder.rglob("*") if each.is_file())

    def heads(self, address, *patterns):
        """Args:
            address: repository to ask.
            patterns: names to ask for.

        Returns:
            Each name with its commit.

        Raises:
            Unanswered: the repository did not answer.
        """
        try:
            answer = self.call(["ls-remote", address, *patterns], b"", {}, NETWORK)
        except GitError as error:
            raise Unanswered(str(error)) from error
        pairs = [line.split("\t", 1) for line in answer.decode("utf-8", errors="replace").splitlines()]
        return {name: commit for commit, name in pairs if COMMIT.fullmatch(commit)}
