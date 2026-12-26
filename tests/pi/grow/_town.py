import os
import random
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from walle_grow.git import COMMIT, Git
from walle_grow.github import Github, Places, moment
from walle_grow.rules import PLACE, rules_of
from walle_grow.state import build

from tests.pi.grow._hub import FORK, OWNER, TODAY, Hub, Request, serve

MODEL = "Model: Claude Opus 5.6"
SOMEBODY = {
    "GIT_AUTHOR_NAME": "somebody",
    "GIT_AUTHOR_EMAIL": "somebody@localhost",
    "GIT_COMMITTER_NAME": "somebody",
    "GIT_COMMITTER_EMAIL": "somebody@localhost",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_NOSYSTEM": "1",
}
TEST = "import unittest\n\n\nclass Light(unittest.TestCase):\n    def test_on(self):\n        self.assertTrue(True)\n"
TWO_TESTS = f"{TEST}\n    def test_off(self):\n        self.assertFalse(False)\n"


def skill(name):
    """Args:
        name: name of a skill.

    Returns:
        A page for it.
    """
    return skill_that(name, "does something")


def skill_that(name, says):
    """Args:
        name: name of a skill.
        says: what it does.

    Returns:
        Its page.
    """
    return f"---\nname: {name}\ndescription: {says}\n---\n\n{says}\n"


def noise(seed, size):
    """Args:
        seed: another one gives another noise.
        size: bytes it takes on the disk.

    Returns:
        A page that no program can pack into less.
    """
    return random.Random(seed).randbytes(size).hex()


START = {
    "inner/SOUL.md": "I am walle.\n",
    "inner/skills/care/walle-order-check/SKILL.md": skill("walle-order-check"),
    "inner/skills/home/walle-light-switch/SKILL.md": skill("walle-light-switch"),
    "tests/skills/__init__.py": "",
    "tests/skills/protected/__init__.py": "",
    "tests/skills/protected/test_private_words.py": TEST,
    "tests/skills/light/__init__.py": "",
    "tests/skills/light/deep/__init__.py": "",
    "tests/skills/light/deep/test_deep.py": TEST,
    "tests/skills/light/rig.py": "READY = True\n",
    "tests/skills/light/test_light.py": TWO_TESTS,
    "docs/guide/start.md": "Welcome.\n",
    "Makefile": "help:\n",
    PLACE: Path(__file__).with_name("rules.toml").read_text(encoding="utf-8"),
}


def git(folder, *words, given=b"", extra=None):
    """Args:
        folder: a bare repository.
        words: arguments of git.
        given: bytes it reads.
        extra: variables for this one call.

    Returns:
        What it wrote.
    """
    done = subprocess.run(
        ["git", f"--git-dir={folder}", *words],
        input=given,
        capture_output=True,
        env=os.environ | SOMEBODY | (extra or {}),
        check=True,
    )
    return done.stdout.decode().strip()


def write(folder, files, message, *parents, when=None):
    """Args:
        folder: a bare repository.
        files: path to text, to a pair of mode and text or something git holds, or to None when it goes away.
        message: text of the commit.
        parents: commits it follows; the files change those of the first one.
        when: Unix time it carries, or None for now.

    Returns:
        The new commit.
    """
    says = message.encode()
    lines = [b"commit refs/town/new\ncommitter somebody <somebody@localhost> %d +0000\n" % (when or time.time())]
    lines.append(b"data %d\n%s\n" % (len(says), says))
    lines += [f"{word} {parent}\n".encode() for word, parent in zip(["from", "merge", "merge"], parents, strict=False)]
    for path, new in files.items():
        mode, text = new if isinstance(new, tuple) else ("100644", new)
        name = '"{}"'.format(path.replace("\n", "\\n"))
        if text is None:
            lines.append(f"D {name}\n".encode())
        elif COMMIT.fullmatch(text):
            lines.append(f"M {mode} {text} {name}\n".encode())
        else:
            lines.append(f"M {mode} inline {name}\ndata {len(text.encode())}\n{text}\n".encode())
    git(folder, "fast-import", "--quiet", "--force", given=b"".join(lines))
    return git(folder, "rev-parse", "refs/town/new")


class Town:
    def __init__(self, folder):
        """Args:
            folder: an empty folder.
        """
        self.site = folder / "site"
        self.owner, self.fork = self.site / f"{OWNER}.git", self.site / f"{FORK}.git"
        for home in (self.owner, self.fork):
            home.mkdir(parents=True)
            subprocess.run(["git", "init", "--quiet", "--bare", "--initial-branch=main", str(home)], check=True)
        (self.fork / "objects/info/alternates").write_text(f"{self.owner}/objects\n")
        self.hub = Hub(taken=self.open, fits=self.fits)
        self.first = write(self.owner, START, "Start", when=moment(f"{TODAY}T00:00:00Z"))
        git(self.owner, "update-ref", "refs/heads/main", self.first)
        git(self.fork, "update-ref", "refs/heads/main", self.first)
        self.places = Places(str(self.site), OWNER, FORK, "main", "inner-live")

    def merge(self, files, message, *more):
        """Args:
            files: what changes on the owner's main.
            message: text of the commit.
            more: further parents, such as a pull request that was merged.

        Returns:
            The newest commit of the owner's main.
        """
        there = git(self.owner, "for-each-ref", "--format=%(objectname)", "refs/heads/main")
        commit = write(self.owner, files, message, *([there] if there else []), *more)
        git(self.owner, "update-ref", "refs/heads/main", commit)
        return commit

    def push(self, branch, files, **other):
        """Args:
            branch: branch of the fork that walle pushes.
            files: what changes on it.
            other: message of the commit, and start, the commit it follows, when they are not as usual.

        Returns:
            Its newest commit. An open pull request of this branch follows it, as on GitHub.
        """
        usual = {"message": f"Change {branch}\n\n{MODEL}\n", "start": self.first} | other
        commit = write(self.fork, files, usual["message"], usual["start"])
        git(self.fork, "update-ref", f"refs/heads/{branch}", commit)
        for each in self.hub.requests:
            if each.state == "open" and each.branch == branch:
                each.head = commit
                self.show(each)
        return commit

    def show(self, request):
        """Args:
            request: a pull request whose newest commit the owner's repository shows.
        """
        there = f"refs/heads/{request.branch}:refs/pull/{request.number}/head"
        git(self.owner, "fetch", "--quiet", str(self.fork), f"+{there}")

    def open(self, branch, title, body=""):
        """Args:
            branch: branch of the fork.
            title: title of the pull request.
            body: its text.

        Returns:
            Its number.
        """
        head = git(self.fork, "rev-parse", f"refs/heads/{branch}")
        request = Request(len(self.hub.requests) + 1, head, branch, title, body)
        self.hub.requests.append(request)
        self.show(request)
        return request.number

    def fits(self, request):
        """Args:
            request: a pull request.

        Returns:
            Whether it can be merged into its base, or into main when that branch is not here.
        """
        words = ("merge-tree", "--write-tree", "refs/heads/main", f"refs/pull/{request.number}/head")
        return subprocess.run(["git", f"--git-dir={self.owner}", *words], capture_output=True, check=False).returncode == 0

    def green(self, head):
        """Args:
            head: a commit whose checks all pass.
        """
        for path in (".github/workflows/quality.yml", ".github/workflows/tests.yml"):
            self.hub.run(head, path)

    def offer(self, files, **other):
        """Args:
            files: what the change touches.
            other: branch, message of the commit and start, when they are not as usual.

        Returns:
            Its pull request, open and green.
        """
        usual = {"branch": f"feature/change-{len(self.hub.requests) + 1}"} | other
        name = usual.pop("branch")
        self.green(self.push(name, files, **usual))
        return self.hub.requests[self.open(name, f"Change {name}") - 1]


class TownTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.town = Town(self.folder)
        server = serve(self.town.hub, 0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.api = f"http://127.0.0.1:{server.server_port}"
        self.git = Git(self.folder / "store.git")

    def build(self):
        """Returns:
            The live state as the box and the Pi build it.
        """
        return build(self.git, Github(self.api, self.town.places, ""), self.town.places)

    def numbers(self):
        """Returns:
            Numbers of the pull requests that are live.
        """
        return [pull.number for pull in self.build().joined]

    def turns(self):
        """Returns:
            Number of each waiting pull request with those whose turn it is.
        """
        return {pull.number: {reason.who for reason in reasons} for pull, reasons in self.build().waiting}

    def text(self, commit, path):
        """Args:
            commit: a live state.
            path: a file.

        Returns:
            Its text there, or None when it is not there.
        """
        return self.git.text("show", f"{commit}:{path}") if self.git.named(f"{commit}:{path}") else None

    def rules(self):
        """Returns:
            The rules of the owner's main.
        """
        self.build()
        return rules_of(self.git, "refs/owner/main")
