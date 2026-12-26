import contextlib
import hashlib
import io
import json
import os
import re
import signal
import tarfile
from pathlib import Path

from walle_grow.changes import files
from walle_grow.git import (
    COMMIT,
    MOST_BYTES,
    GitError,
    Limit,
    brief,
    run,
)

INSIDE = Path(__file__).parent / "inside"
SIGN = "walle-deploy.service"
SIGN_SECONDS = 3600
OWN = "walle grows"
STANDING = {"active", "activating"}
LINE = 4096
PAGE = 65536
SHORT = Limit(60, LINE)
STATE = Limit(60, PAGE)
SCRIPT = Limit(120, LINE)
RULES = Limit(120, MOST_BYTES)
PUSH = Limit(120, LINE)
MOST_ENTRIES = 2300
READING_SECONDS = 30
REST_SECONDS = 60
HANG_SECONDS = 600
RESTART = Limit(300, LINE)
INNER = "inner"
SOUL = "SOUL.md"
SKILLS = "skills/charter"
SERVING = {"running", "degraded"}
IMAGE = re.compile(r"sha256:[0-9a-f]{64}")


class BoxError(Exception):
    pass


class Deployed(BoxError):
    pass


class Busy(BoxError):
    pass


class Held(BoxError):
    pass


@contextlib.contextmanager
def within(seconds):
    """Args:
        seconds: time for what happens meanwhile.

    Yields:
        Nothing.

    Raises:
        BoxError: it took longer.
    """

    def stop(*_):
        raise BoxError("the box sends nonsense that takes too long to read")

    before = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


def expected(git, commit):
    """Args:
        git: repository that holds the commit.
        commit: what Hermes should have loaded.

    Returns:
        Every rule and skill it gives him, as path in his folder to the name of its content.
    """
    found = {}
    for path, one in files(git, commit).items():
        if path == f"{INNER}/{SOUL}":
            found[SOUL] = one.blob
        elif path.startswith(f"{INNER}/skills/"):
            found[f"{SKILLS}/{path.removeprefix(f'{INNER}/skills/')}"] = one.blob
    return found


class Box:
    def __init__(self, instance, project, settings):
        """Args:
            instance: Incus instance walle lives in.
            project: Incus project of that instance.
            settings: the settings of this program.
        """
        self.start = ["incus", "exec", instance, "--project", project, "-T", "--"]
        self.container = settings["container"]
        self.data = settings["data"]
        self.clone = f"{self.data}/charter"
        self.held = f"{self.clone}/.git/held.git"

    def run(self, words, limit):
        """Args:
            words: a command inside the box.
            limit: time after which it is given up, and how much its answer may hold.

        Returns:
            The bytes it wrote. walle is root there, so nobody may believe them without a check.

        Raises:
            BoxError: it failed, ran too long or wrote too much.
        """
        try:
            status, said, complaint = run([*self.start, *words], b"", os.environ, limit, brief)
        except OSError as error:
            raise BoxError(f"{words[0]} in the box: {error}") from error
        if status != 0:
            raise BoxError(f"{words[0]} {words[1]} in the box ended with status {status}") from BoxError(complaint)
        return said

    def hermes(self, limit, *words):
        """Args:
            limit: time after which it is given up, and how much its answer may hold.
            words: a command inside the container of Hermes.

        Returns:
            The bytes it wrote.
        """
        return self.run(["docker", "exec", self.container, *words], limit)

    def beside(self, program):
        """Args:
            program: a program of the image Hermes runs in.

        Returns:
            The command that starts it with the files of Hermes, also while Hermes himself lies on the ground.
        """
        said = self.run(["docker", "inspect", "--format", "{{.Image}}", self.container], SHORT)
        image = said.decode("ascii", errors="replace").strip()
        if not IMAGE.fullmatch(image):
            raise BoxError("the box names no image of Hermes")
        return ["docker", "run", "--rm", "--interactive", "--network", "none", "--user", "0:0"] + [
            *("--volumes-from", self.container, "--entrypoint", program, image)
        ]

    def inside(self, name):
        """Args:
            name: a file of this program that runs in the box.

        Returns:
            Its text.
        """
        return (INSIDE / name).read_text(encoding="utf-8")

    def script(self, name, *given):
        """Args:
            name: one of the scripts of this program that run beside Hermes.
            given: its arguments.

        Returns:
            The bytes it wrote.
        """
        return self.run([*self.beside("sh"), "-c", self.inside(f"{name}.sh"), name, *given], SCRIPT)

    def left_locks(self):
        """Returns:
            The locks that a killed git left where the loader of Hermes reads. Each of them was there before the box was
            asked whether a git works there.

        Raises:
            Held: one still does, so they may be its own. One that has worked for ten minutes hangs and does not count.
        """
        locks = self.script("locks", self.clone, self.held).decode("utf-8", errors="replace").splitlines()
        if locks:
            try:
                self.run(["sh", "-c", self.inside("rest.sh"), "rest", self.clone, str(REST_SECONDS), str(HANG_SECONDS)], SCRIPT)
            except BoxError as error:
                raise Held("a git still works in the folder his loader reads") from error
        return locks

    def holds(self):
        """Returns:
            The commit that waits for the next start of Hermes, or "" when the loader asks GitHub.
        """
        try:
            said = self.hermes(SHORT, "cat", f"{self.held}/refs/heads/main").decode("ascii", errors="replace").strip()
        except BoxError:
            return ""
        return said if COMMIT.fullmatch(said) else ""

    def source(self):
        """Returns:
            Repository and branch the loader of Hermes is set to.
        """
        said = self.hermes(SHORT, "printenv", "HERMES_CHARTER_REPOSITORY", "HERMES_CHARTER_BRANCH")
        return said.decode("utf-8", errors="replace").split()

    def loaded(self):
        """Returns:
            The commit the loader took at the last start.
        """
        said = self.hermes(SHORT, "git", "-c", f"safe.directory={self.clone}", "-C", self.clone, "rev-parse", "HEAD")
        commit = said.decode("ascii", errors="replace").strip()
        if not COMMIT.fullmatch(commit):
            raise BoxError("the box names no commit")
        return commit

    def rules(self):
        """Returns:
            Every rule and skill Hermes works with, as path to the name git gives its content.
        """
        packed = self.hermes(RULES, "tar", "-C", self.data, "-cf", "-", SOUL, SKILLS)
        found = {}
        try:
            with within(READING_SECONDS), tarfile.open(fileobj=io.BytesIO(packed), mode="r:") as box:
                for count, one in enumerate(box):
                    if count >= MOST_ENTRIES or not 0 <= one.size <= MOST_BYTES or one.issparse():
                        raise BoxError("the box sends nonsense instead of his rules")
                    if one.isfile():
                        body = box.extractfile(one).read()
                        found[one.name] = hashlib.sha1(b"blob %d\0" % len(body) + body, usedforsecurity=False).hexdigest()
        except (tarfile.TarError, LookupError, OSError, OverflowError, RecursionError, ValueError) as error:
            raise BoxError(f"the box sends no readable rules: {error}") from error
        return found

    def is_healthy(self):
        """Returns:
            Whether Docker calls Hermes healthy.
        """
        said = self.run(["docker", "inspect", "--format", "{{.State.Health.Status}}", self.container], SHORT)
        return said.strip() == b"healthy"

    def is_quiet(self):
        """Returns:
            Whether Hermes says that nobody waits for an answer and no job of his timetable runs.
        """
        count, question = (self.inside(name) for name in ("jobs.py", "jobs.sql"))
        jobs = self.hermes(SHORT, "python3", "-c", count, f"{self.data}/cron/executions.db", question)
        try:
            said = json.loads(self.hermes(STATE, "cat", f"{self.data}/gateway_state.json"))
            return said["gateway_state"] in SERVING and said["active_agents"] == 0 and int(jobs) == 0
        except (KeyError, RecursionError, TypeError, ValueError) as error:
            raise BoxError(f"Hermes does not say whether he is busy: {error}") from error

    def sign(self):
        """Returns:
            Who put up the sign that keeps the watcher of the containers calm, or "" when it is down.
        """
        said = self.run(["systemctl", "show", "--property=ActiveState,Description", SIGN], SHORT)
        lines = said.decode("utf-8", errors="replace").splitlines()
        values = dict(line.split("=", 1) for line in lines if "=" in line)
        return values.get("Description", "") if values.get("ActiveState") in STANDING else ""

    def is_deployed(self):
        """Returns:
            Whether a deploy of the box runs now.
        """
        return self.sign() not in ("", OWN)

    def raise_sign(self):
        """Raises:
            BoxError: a deploy put the same sign up a moment ago. One that stands already serves as well.
        """
        if self.sign():
            return
        words = ["systemd-run", "--quiet", "--collect", f"--unit={SIGN}", f"--description={OWN}"]
        self.run([*words, f"--property=RuntimeMaxSec={SIGN_SECONDS}", "sleep", "infinity"], SHORT)

    def lower_sign(self):
        """Raises:
            BoxError: the box does not answer; the sign also ends by itself.
        """
        if self.sign() == OWN:
            self.run(["systemctl", "stop", SIGN], SHORT)

    def take(self, git, commit, address):
        """Args:
            git: repository of the Pi that holds the commit.
            commit: what the next start of Hermes loads.
            address: repository the loader asks for.

        Raises:
            Held: a git of somebody else still works there.
            BoxError: the box did not take it.
        """
        self.script("hold", self.clone, self.held, *self.left_locks())
        way = " ".join([*self.start, *self.beside("git-receive-pack"), self.held])
        try:
            words = ["push", "--quiet", "--force", f"ext::{way}", f"{commit}:refs/heads/main"]
            git.call(words, b"", {"GIT_ALLOW_PROTOCOL": "ext"}, PUSH)
        except GitError as error:
            raise BoxError("the box did not take the commit") from error
        self.script("point", self.clone, self.held, address)

    def release(self):
        """Returns:
            Nothing; from the next start on the loader asks the address itself again.

        Raises:
            Held: a git of somebody else still works there.
        """
        self.script("release", self.clone, self.held, *self.left_locks())

    def job(self, name):
        """Args:
            name: start or pause, for the job in the timetable of Hermes that opens the pull requests.
        """
        self.hermes(SCRIPT, "sh", "-c", self.inside(f"{name}.sh"), name, self.data)

    def restart(self):
        """Raises:
            BoxError: Docker did not restart Hermes.
        """
        self.run(["docker", "restart", self.container], RESTART)

    def say(self, target, text):
        """Args:
            target: messenger, or messenger and room.
            text: one message, sent by walle's own account.
        """
        self.hermes(SHORT, "hermes", "send", "--quiet", "--to", target, "--", text)
