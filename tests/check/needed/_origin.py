import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
BEFORE_OF_THE_PUSH = "${{ github.event.before }}"
PARTS = ("scripts/check", "tests/pi/grow/journey")


def step_named(name):
    workflow = yaml.load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    return next(step for step in workflow["jobs"]["folders"]["steps"] if "id" in step and step["id"] == name)


class Origin(unittest.TestCase):
    step = ""

    def setUp(self):
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.origin = Path(room.name) / "origin"
        self.checkout = Path(room.name) / "checkout"
        self.origin.mkdir()
        self.git("init", "--quiet", "--initial-branch=main")
        for part in PARTS:
            shutil.copytree(ROOT / part, self.origin / part)
        self.first = self.commit("README.md")
        self.before = self.first

    def git(self, *words, where=None):
        around = os.environ | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        identity = ("-c", "user.name=t", "-c", "user.email=t@localhost")
        return subprocess.run(["git", *identity, *words], cwd=where or self.origin, env=around, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name):
        path = self.origin / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{name}\n", encoding="utf-8")
        self.git("add", "--all")
        self.git("commit", "--quiet", "--message", name)
        return self.git("rev-parse", "HEAD")

    def merged(self, *names):
        self.git("switch", "--quiet", "--create", "change")
        for name in names:
            self.commit(name)
        self.git("switch", "--quiet", "main")
        self.git("merge", "--quiet", "--no-ff", "--no-edit", "change")

    def needed(self, event):
        self.git("clone", "--quiet", "--depth=2", self.origin.as_uri(), str(self.checkout), where=self.origin.parent)
        step = step_named(self.step)
        values = {BEFORE_OF_THE_PUSH: self.before}
        given = {name: values[value] for name, value in step["env"].items()} if "env" in step else {}
        output = self.origin.parent / "output"
        around = os.environ | given | {"GITHUB_EVENT_NAME": event, "GITHUB_OUTPUT": str(output)}
        subprocess.run(["bash", "-e", "-o", "pipefail", "-c", step["run"]], cwd=self.checkout, env=around, check=True, capture_output=True)
        return output.read_text(encoding="utf-8").strip()
