import re
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.pi.grow import REPO
from tests.pi.grow._town import MODEL

PAGE = REPO / "inner/skills/care/walle-skill-grow/SKILL.md"
MISSING = re.compile(r"`(git commit --amend [^`]*)`")


class Advice(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.git("init", "--quiet")
        self.write("water.md", "Water the plants.\n")
        self.git("commit", "--quiet", "--message", "Water the plants")

    def git(self, *words):
        """Args:
            words: arguments of git.

        Returns:
            What it wrote in the repository walle works in.
        """
        who = ("-c", "user.name=walle", "-c", "user.email=walle@localhost", "-c", "commit.gpgsign=false")
        return subprocess.run(["git", *who, *words], cwd=self.folder, capture_output=True, text=True, check=True).stdout

    def write(self, name, text):
        """Args:
            name: a file that is staged after that.
            text: what it holds.
        """
        (self.folder / name).write_text(text)
        self.git("add", name)

    def test_the_missing_model_line_comes_alone_and_what_is_staged_stays_staged(self):
        self.write("fish.md", "Feed the fish.\n")
        command = MISSING.search(PAGE.read_text(encoding="utf-8"))[1]
        self.git(*shlex.split(command.replace("Model: ...", MODEL))[1:])
        self.assertEqual(["Water the plants", "", MODEL], self.git("log", "-1", "--format=%B").split("\n")[:3])
        self.assertEqual("water.md\n", self.git("ls-tree", "--name-only", "HEAD"))
        self.assertEqual("fish.md\n", self.git("diff", "--cached", "--name-only"))
