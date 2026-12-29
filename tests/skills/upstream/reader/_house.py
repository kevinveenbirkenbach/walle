import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from . import HERE, READER
from ._models import Models

ASTRA, OPUS = "GPT Astra 6.3", "Claude Opus 5.6"
KEY = "Bearer a-key-of-the-test"
PURPOSE = "Water the plants when the ground is dry."
IDENTITY = {
    "GIT_AUTHOR_NAME": "a",
    "GIT_AUTHOR_EMAIL": "a@example.org",
    "GIT_COMMITTER_NAME": "a",
    "GIT_COMMITTER_EMAIL": "a@example.org",
}


class House(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.models = Models()
        self.addCleanup(self.models.close)
        self.repo = self.root / "role"
        self.store = self.root / "store"
        self.tables = self.root / "tables"
        for each in (self.repo, self.store, self.tables):
            each.mkdir()
        self.table("models.toml", {})
        self.settings(seconds="5")
        (self.store / "gateway.txt").write_text(f"{self.models.url}/v1\n", encoding="utf-8")
        (self.store / "gateway.header").write_text(f"Authorization: {KEY}\n", encoding="utf-8")
        self.git("init", "-q", "-b", "main")
        self.base = self.commit({"CONTRIBUTING.md": "Write a test.\n", "water.sh": "echo dry\n"}, "Start")
        self.git("checkout", "-q", "-b", "change")

    def table(self, name, changes):
        """Args:
            name: a table of the reader.
            changes: key to the new value of every line that sets it.
        """
        text = (READER / name).read_text(encoding="utf-8")
        for key, value in changes.items():
            text, count = re.subn(rf"^{key} = .*$", f"{key} = {value}", text, flags=re.MULTILINE)
            self.assertGreater(count, 0)
        (self.tables / name).write_text(text, encoding="utf-8")

    def read(self, name):
        """Args:
            name: a table of the reader.

        Returns:
            What it says in this test.
        """
        return tomllib.loads((self.tables / name).read_text(encoding="utf-8"))

    def call(self, model):
        """Args:
            model: its name in a commit.

        Returns:
            Its name on the way it is asked.
        """
        (row,) = [row for row in self.read("models.toml")["model"] if row["name"] == model]
        return row["call"]

    def settings(self, **changes):
        """Args:
            changes: key to the new value; the store is the one of this test, and the reader is switched on.
        """
        self.table("settings.toml", {"on": "true", "store": json.dumps(str(self.store))} | changes)

    def git(self, *words):
        """Args:
            words: a command of git.

        Returns:
            What it wrote.
        """
        command = ["git", "-C", str(self.repo), "-c", "commit.gpgsign=false", *words]
        done = subprocess.run(command, env=os.environ | IDENTITY, capture_output=True, text=True, check=True)
        return done.stdout.strip()

    def commit(self, files, message):
        """Args:
            files: path to its new text or bytes.
            message: of the commit.

        Returns:
            Its id.
        """
        for path, content in files.items():
            place = self.repo / path
            place.parent.mkdir(parents=True, exist_ok=True)
            place.write_bytes(content if isinstance(content, bytes) else content.encode())
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def change(self, writer, text):
        """Args:
            writer: the model that wrote it.
            text: new content of the script.

        Returns:
            The id of the new commit.
        """
        return self.commit({"water.sh": text}, f"Water\n\nModel: {writer}")

    def start(self, *words):
        """Args:
            words: what the reader is asked.

        Returns:
            The running program.
        """
        command = [sys.executable, "-B", "-m", "walle_reader", str(self.tables), *words]
        paths = f"{HERE}{os.pathsep}{os.environ['PATH']}"
        around = os.environ | {"PATH": paths, "MODELS": self.models.url}
        pipe = subprocess.PIPE
        return subprocess.Popen(command, cwd=READER, env=around, stdout=pipe, stderr=pipe, text=True)

    def words(self, commit):
        """Args:
            commit: id of a commit.

        Returns:
            The words that ask whether it may go out.
        """
        ask = {"repo": self.repo, "base": self.base, "commit": commit, "name": "plants/change", "purpose": PURPOSE}
        return ["read", *(word for key, value in ask.items() for word in (f"--{key}", str(value)))]

    def ask(self, commit):
        """Args:
            commit: id of a commit.

        Returns:
            What the reader says about it.
        """
        said, wrong = self.start(*self.words(commit)).communicate(timeout=60)
        self.assertEqual(wrong, "")
        return json.loads(said)

    def report(self):
        """Returns:
            The lines for the daily report.
        """
        return self.start("report").communicate(timeout=60)[0].splitlines()

    def questions(self):
        """Returns:
            Every text a model got.
        """
        asked = [each["body"]["messages"][0]["content"] for each in self.models.sent]
        return asked + [each["argv"][-1] for each in self.models.called]
