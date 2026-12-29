import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import TestCase, mock

from walle_upstream.outside import reader
from walle_upstream.settings import load
from walle_upstream.steps.turn import take

from .. import SKILL

STUBS = Path(__file__).resolve().parent
REAL_GIT = shutil.which("git")
SITE = "https://github.com/"
ORIGINAL = "infinito-nexus/i8-role-noticeboard"
FORK = "wallededomo/i8-role-noticeboard"
ROLE = "web-app-noticeboard"
SENT = "upstream-send/clock"


def ran(kind, conclusion):
    return {"kind": kind, "status": "completed" if conclusion else "in_progress", "conclusion": conclusion}


GREEN = [ran("workflow_runs", "success"), ran("check_runs", "success"), ran("check_runs", "skipped")]
RED = [ran("workflow_runs", "failure"), ran("check_runs", "failure"), *GREEN]
RUNNING = [ran("workflow_runs", None), *GREEN]
SETTINGS = 'account = "wallededomo"\ninventory = "walle.yml"\nforks = "forks.yml"\nwords = "words.txt"\n'
MESSAGE = "feat: a clock on the page"
WORDS = "Rumpelstilz\nMain Street 5\n"
SENTENCE = "An AI wrote this change (Tiny 1), and an AI of another maker read it before it was sent (Large 2)."


def verdict(word, text, *findings):
    """
    Args:
        word: go, wait or repair.
        text: The sentence for the pull request or the reason.
        findings: Line, grade and words of what the second reader found in clock.html.

    Returns:
        What he prints.
    """
    found = [{"path": "clock.html", "line": line, "grade": grade, "wrong": wrong} for line, grade, wrong in findings]
    return json.dumps({"verdict": word, "text": text, "findings": found})


class Bench(TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.top = Path(scratch.name)
        self.folder = self.top / "upstream"
        self.now = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0)
        self.place_programs()
        self.store(repos={}, checks={}, pulls=[], releases={}, calls=[], trouble=None, refuse=None, minutes=0, clock=self.stamp(0))
        self.reader(says=verdict("go", SENTENCE), wrong="", code=0, report=[], seconds=0, meanwhile=[], asked=[])
        self.sources = {}
        self.fork, self.role = FORK, ROLE
        self.message, self.files = MESSAGE, {"clock.html": "tick\n"}
        self.squash = True
        self.folder.mkdir()
        self.write("settings.toml", SETTINGS)
        self.write("words.txt", WORDS)
        self.write("forks.yml", "applications: {}\n")
        self.make_pair(ORIGINAL, FORK)

    def place_programs(self):
        programs = self.top / "bin"
        programs.mkdir()
        gh = programs / "gh"
        gh.write_text(f"#!{sys.executable} -IS\n" + (STUBS / "_stand_in.py").read_text(encoding="utf-8"), encoding="utf-8")
        gh.chmod(0o755)
        shutil.copy(STUBS / "git.sh", programs / "git")
        place = mock.patch.object(reader, "PLACE", STUBS / "reader")
        place.start()
        self.addCleanup(place.stop)
        config = self.top / "gitconfig"
        config.write_text(
            f'[user]\n\tname = walle\n\temail = walle@example.org\n[init]\n\tdefaultBranch = main\n[url "{self.top}/github/"]\n\tinsteadOf = {SITE}\n',
            encoding="utf-8",
        )
        kept = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        kept |= {
            "PATH": f"{programs}:{os.environ['PATH']}",
            "STAND_IN": str(self.top),
            "REAL_GIT": REAL_GIT,
            "REAL_PYTHON": sys.executable,
            "AT_HOME": str(STUBS / "_at_home.py"),
            "READER": str(STUBS / "reader"),
            "GIT_CONFIG_GLOBAL": str(config),
            "GIT_CONFIG_SYSTEM": os.devnull,
        }
        patch = mock.patch.dict(os.environ, kept, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def store(self, **changes):
        path = self.top / "gh.json"
        found = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        found |= changes
        path.write_text(json.dumps(found), encoding="utf-8")
        return found

    def reader(self, **changes):
        """
        Args:
            changes: What the second reader does from now on.

        Returns:
            What he does and what he was asked.
        """
        path = self.top / "reader.json"
        found = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        found |= changes
        path.write_text(json.dumps(found), encoding="utf-8")
        return found

    def stamp(self, hours):
        return (self.now - timedelta(hours=hours)).isoformat()

    def write(self, name, text):
        (self.folder / name).write_text(text, encoding="utf-8")

    def git(self, folder, *args):
        done = subprocess.run(["git", *args], cwd=folder, capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def make_pair(self, original, fork):
        desk = self.top / "desk" / fork
        desk.mkdir(parents=True)
        self.git(desk, "init", "--quiet")
        (desk / "README.md").write_text("one\ntwo\nthree\n", encoding="utf-8")
        self.git(desk, "add", ".")
        self.git(desk, "commit", "--quiet", "-m", "first")
        for slug, name in ((original, "original"), (fork, "fork")):
            place = self.top / "github" / slug
            place.mkdir(parents=True)
            self.git(place, "init", "--quiet", "--bare")
            self.git(desk, "remote", "add", name, str(place))
            self.git(desk, "push", "--quiet", name, "main")
        shutil.copy(STUBS / "moves_forward.sh", self.top / "github" / fork / "hooks" / "update")
        repos = self.store()["repos"]
        repos[original] = {"parent": None, "main": "main"}
        repos[fork] = {"parent": original, "main": "main"}
        self.store(repos=repos)

    def commit(self, remote, branch, files):
        """
        Args:
            remote: original or fork, where the commit goes.
            branch: Its branch there, which starts at the main one of that place.
            files: Name and content of what it changes.
        """
        return self.commit_on(f"{remote}/main", remote, branch, files)

    def commit_on(self, base, remote, branch, files):
        """
        Args:
            base: What the branch starts from when it does not exist yet.
            remote: original or fork, where the commit goes.
            branch: Its branch there.
            files: Name and content of what it changes.
        """
        desk = self.top / "desk" / self.fork
        self.git(desk, "fetch", "--quiet", "--prune", "--all")
        start = f"{remote}/{branch}" if self.tip(remote, branch) else base
        self.git(desk, "checkout", "--quiet", "--detach", start)
        for name, text in files.items():
            path = desk / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode())
        self.git(desk, "add", ".")
        self.git(desk, "commit", "--quiet", "-m", self.message)
        self.git(desk, "push", "--quiet", remote, f"HEAD:refs/heads/{branch}")
        return self.git(desk, "rev-parse", "HEAD")

    def commit_bytes(self, branch, name, content):
        """
        Args:
            branch: A new branch of the fork.
            name: A file.
            content: What it holds, which does not have to be a text.
        """
        desk = self.top / "desk" / self.fork
        self.git(desk, "fetch", "--quiet", "--prune", "--all")
        self.git(desk, "checkout", "--quiet", "--detach", "fork/main")
        (desk / name).write_bytes(content)
        self.git(desk, "add", ".")
        self.git(desk, "commit", "--quiet", "-m", self.message)
        self.git(desk, "push", "--quiet", "fork", f"HEAD:refs/heads/{branch}")

    def commit_as(self, message, branch, files):
        """
        Args:
            message: What the commit in the fork says.
            branch: Its branch.
            files: Name and content of what it changes.
        """
        with mock.patch.object(self, "message", message):
            return self.commit("fork", branch, files)

    def tip(self, remote, branch):
        rows = self.git(self.top / "desk" / self.fork, "ls-remote", remote, f"refs/heads/{branch}")
        return rows.split("\t")[0]

    def head(self, branch):
        return self.tip("fork", branch)

    def branches(self):
        rows = self.git(self.top / "desk" / FORK, "ls-remote", "--heads", "fork").splitlines()
        return sorted(row.split("refs/heads/")[1] for row in rows)

    def checks(self, commit, rows):
        self.store(checks={**self.store()["checks"], commit: rows})

    def at_home(self, commit, hours):
        self.sources[self.role] = (self.fork, commit)
        rows = [
            f"  {name}:\n    port: 1\n    source:\n      url: {SITE}{slug}\n      version: {version}  # runs at home\n"
            for name, (slug, version) in self.sources.items()
        ]
        self.write("walle.yml", "applications:\n" + "".join(rows) + "users: {}\n")
        self.deployed(commit, hours)

    def note(self, hours, what, **words):
        with (self.folder / "deploys.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps({"what": what, "role": self.role, "time": self.stamp(hours), **words}) + "\n")

    def deployed(self, commit, hours):
        words = {"fork": self.fork, "commit": commit, "deploy": f"{commit} {hours}"}
        self.note(hours, "start", **words)
        self.note(hours, "end", green=True, **words)

    def fault(self, hours):
        self.note(hours, "fault")

    def forget_deploys(self):
        (self.folder / "deploys.jsonl").unlink()

    def meanwhile(self, at, *commands):
        """
        Args:
            at: Words of a call of git or gh. Right before it something else happens, once.
            commands: What happens then, as words for the shell.
        """
        (self.top / "meanwhile.at").write_text(at, encoding="utf-8")
        (self.top / "meanwhile.sh").write_text("\n".join(shlex.join(map(str, each)) for each in commands), encoding="utf-8")

    def assert_happened(self):
        self.assertTrue((self.top / "meanwhile.done").exists())
        self.assertFalse((self.top / "meanwhile.failed").exists())

    def pushing(self, commit, branch):
        """
        Args:
            commit: A commit that lies on the desk.
            branch: The branch of the fork it goes to.

        Returns:
            The command that pushes it there.
        """
        return ("git", "-C", self.top / "desk" / self.fork, "push", "--quiet", "--force", "fork", f"{commit}:refs/heads/{branch}")

    def unpushed(self, branch, files):
        """
        Args:
            branch: The branch of the fork the commit continues.
            files: Name and content of what it changes.

        Returns:
            A commit that lies on the desk only.
        """
        before = self.head(branch)
        commit = self.commit("fork", branch, files)
        self.git(self.top / "github" / self.fork, "update-ref", f"refs/heads/{branch}", before)
        return commit

    def is_told(self, text, sentence):
        """
        Args:
            text: What a run said.
            sentence: One of the sentences of the report, with its gaps.
        """
        parts = re.split(r"\{\w+\}", sentence)
        return re.search(".*".join(map(re.escape, parts)), text) is not None

    def assert_told(self, text, *sentences):
        for sentence in sentences:
            self.assertTrue(self.is_told(text, sentence), (sentence, text))

    def assert_not_told(self, text, *sentences):
        for sentence in sentences:
            self.assertFalse(self.is_told(text, sentence), (sentence, text))

    def ready(self, hours):
        """
        Args:
            hours: How long the change runs at home.

        Returns:
            Its commit, green and at home.
        """
        commit = self.commit("fork", "clock", self.files)
        self.checks(commit, GREEN)
        self.at_home(commit, hours)
        return commit

    def ready_beside_a_private_word(self):
        """
        Returns:
            The commit the original had before it showed that word itself, and the fork took it over.
        """
        desk, base = self.top / "desk" / self.fork, self.tip("original", "main")
        news = self.commit("original", "main", {"note.md": "Rumpelstilz lives here\n"})
        self.git(desk, "push", "--quiet", "fork", f"{news}:refs/heads/main")
        self.git(desk, "fetch", "--quiet", "fork")
        self.ready(25)
        return base

    def start(self, hours, dry):
        """
        Args:
            hours: How much later than now it runs.
            dry: Whether it only says what it would do.
        """
        self.store(clock=(self.now + timedelta(hours=hours)).isoformat())
        before = self.untouched()
        text, close = take(load(self.folder), dry)
        close()
        self.assertEqual(self.untouched(), before)
        return text

    def run_once(self):
        return self.start(0, dry=False)

    def run_later(self, hours):
        return self.start(hours, dry=False)

    def dry_run(self):
        return self.start(0, dry=True)

    def refuse(self, branches, answer):
        """
        Args:
            branches: A part of the names of the branches the fork takes no push for from now on.
            answer: What it says then.
        """
        (self.top / "refused.at").write_text(branches, encoding="utf-8")
        (self.top / "refused").write_text(answer, encoding="utf-8")
        shutil.copy(STUBS / "refuses.sh", self.top / "github" / self.fork / "hooks" / "pre-receive")

    def offline(self, command):
        """
        Args:
            command: The command of git that has no connection from now on.
        """
        (self.top / "offline").write_text(command, encoding="utf-8")

    def online(self):
        (self.top / "offline").unlink()

    def untouched(self):
        """
        Returns:
            Every branch and tag of every original; no run may move one.
        """
        repos = self.store()["repos"]
        return {
            slug: self.git(self.top / "github" / slug, "for-each-ref", "refs/heads", "refs/tags") for slug in repos if not repos[slug]["parent"]
        }

    def pulls(self):
        return self.pulls_at(ORIGINAL)

    def pulls_at(self, slug):
        return [pull for pull in self.store()["pulls"] if pull["at"] == slug]

    def close(self):
        self.end({"merged": False})

    def accept(self):
        desk, pull = self.top / "desk" / FORK, self.pulls()[-1]
        self.git(desk, "fetch", "--quiet", "--all")
        self.git(desk, "checkout", "--quiet", "--detach", "original/main")
        self.git(desk, "merge", *(["--squash"] if self.squash else ["--no-ff", "--no-edit"]), self.head(pull["branch"]))
        if self.squash:
            self.git(desk, "commit", "--quiet", "-m", f"{pull['title']} (#{pull['number']})")
        self.git(desk, "push", "--quiet", "original", "HEAD:refs/heads/main")
        commit = self.git(desk, "rev-parse", "HEAD")
        self.checks(commit, RUNNING)
        self.end({"merged": True, "merged_at": self.stamp(0), "merge_commit_sha": commit})

    def end(self, facts):
        """
        Args:
            facts: What GitHub says from now on about the newest pull request at the original.
        """
        pulls = self.store()["pulls"]
        number = self.pulls()[-1]["number"]
        pull = pulls[number - 1]
        pull |= {"state": "closed", "sha": self.head(pull["branch"]) or pull["sha"], **facts}
        keep = f"{pull['sha']}:refs/pull/{number}/head"
        self.git(self.top / "github" / pull["at"], "fetch", "--quiet", "--force", str(self.top / "github" / pull["fork"]), keep)
        self.store(pulls=pulls)

    def release(self, tag):
        place = self.top / "github" / ORIGINAL
        self.git(place, "tag", tag, self.store()["repos"][ORIGINAL]["main"])
        self.store(releases={ORIGINAL: tag})

    def program(self, *words):
        command = [sys.executable, str(STUBS / "_at_home.py"), "-P", "-m", "walle_upstream", "--folder", str(self.folder), *words]
        env = {**os.environ, "PYTHONPATH": str(SKILL)}
        before = self.untouched()
        done = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
        self.assertEqual(self.untouched(), before)
        return done

    def make(self, *words):
        starts = self.top / "starts"
        starts.mkdir(exist_ok=True)
        shutil.copy(STUBS / "python3.sh", starts / "python3")
        command = ["make", "--silent", f"WALLE_UPSTREAM={self.folder}", *words]
        env = {**os.environ, "PATH": f"{starts}:{os.environ['PATH']}"}
        return subprocess.run(command, cwd=STUBS.parents[4], env=env, capture_output=True, text=True, check=False)
