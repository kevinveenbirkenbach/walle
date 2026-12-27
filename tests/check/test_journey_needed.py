import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
BEFORE_OF_THE_PUSH = "${{ github.event.before }}"
GROWING = "scripts/pi/grow/part"
PAGE = "docs/page.md"


def journey_step():
    workflow = yaml.load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    return next(step for step in workflow["jobs"]["folders"]["steps"] if "id" in step and step["id"] == "journey")


class LongTest(unittest.TestCase):
    def setUp(self):
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.origin = Path(room.name) / "origin"
        self.checkout = Path(room.name) / "checkout"
        self.origin.mkdir()
        self.git("init", "--quiet", "--initial-branch=main")
        shutil.copytree(ROOT / "scripts" / "check", self.origin / "scripts" / "check")
        shutil.copytree(ROOT / "tests" / "pi" / "grow" / "journey", self.origin / "tests" / "pi" / "grow" / "journey")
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
        step = journey_step()
        values = {BEFORE_OF_THE_PUSH: self.before}
        given = {name: values[value] for name, value in step["env"].items()} if "env" in step else {}
        output = self.origin.parent / "output"
        around = os.environ | given | {"GITHUB_EVENT_NAME": event, "GITHUB_OUTPUT": str(output)}
        subprocess.run(["bash", "-e", "-o", "pipefail", "-c", step["run"]], cwd=self.checkout, env=around, check=True, capture_output=True)
        return output.read_text(encoding="utf-8").strip()

    def test_a_push_of_several_commits_is_compared_from_its_first_one(self):
        self.commit(GROWING)
        self.commit("docs/other.md")
        self.commit(PAGE)
        self.assertEqual(self.needed("push"), "needed=true")

    def test_a_push_that_leaves_growing_alone_skips_the_long_test(self):
        self.commit("docs/other.md")
        self.commit(PAGE)
        self.assertEqual(self.needed("push"), "needed=false")

    def test_a_push_of_one_commit(self):
        self.commit(GROWING)
        self.assertEqual(self.needed("push"), "needed=true")

    def test_a_push_of_a_merged_pull_request(self):
        self.merged(GROWING, PAGE)
        self.assertEqual(self.needed("push"), "needed=true")

    def test_a_push_that_makes_the_branch_runs_the_long_test(self):
        self.commit(PAGE)
        self.before = "0" * 40
        self.assertEqual(self.needed("push"), "needed=true")

    def test_a_pull_request_is_compared_with_the_main_it_is_merged_into(self):
        self.merged(PAGE)
        self.assertEqual(self.needed("pull_request"), "needed=false")


if __name__ == "__main__":
    unittest.main()
