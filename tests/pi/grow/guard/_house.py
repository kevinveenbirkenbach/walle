import contextlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest import mock

from walle_grow.box import Fork
from walle_grow.git import Git, GitError
from walle_grow.github import Github
from walle_guard.box import Box
from walle_guard.control import turn_on
from walle_guard.guard import Guard, World
from walle_guard.program import HOMES, PAGES, Program
from walle_guard.store import Store
from walle_guard.trial import Trial

from tests.pi.grow import REPO
from tests.pi.grow._hub import OWNER
from tests.pi.grow._town import TownTest, git, skill, skill_that

HERE = Path(__file__).resolve().parent
PLANTS = "inner/skills/care/walle-plant-water/SKILL.md"
GOOD = {PLANTS: skill("walle-plant-water")}
FISH = {"inner/skills/care/walle-fish-feed/SKILL.md": skill("walle-fish-feed")}
CATS = {"inner/skills/care/walle-cat-greet/SKILL.md": skill("walle-cat-greet")}
BROKEN = {PLANTS: skill_that("walle-plant-water", "BROKEN")}
JOB = "inner/skills/care/walle-skill-grow/job.sh"
PARTS = [REPO / home for home in PAGES.values()]
PARTS += [path for home in HOMES.values() for path in sorted((REPO / home).rglob("*")) if path.suffix in (".py", ".sh", ".sql")]
WRITES = {"fetch", "init", "update-ref", "commit-tree", "write-tree", "read-tree", "update-index", "repack"}
PROGRAM = {JOB: "exit 0\n"} | {str(path.relative_to(REPO)): path.read_text(encoding="utf-8") for path in PARTS}


class HouseTest(TownTest):
    def setUp(self):
        super().setUp()
        self.town.first = self.town.merge(PROGRAM, "The program")
        self.box = self.folder / "box"
        self.data = self.box / "data"
        self.data.mkdir(parents=True)
        self.tools = self.folder / "tools"
        self.tools.mkdir()
        for name in ("incus", "hermes"):
            tool = self.tools / name
            shutil.copy(HERE / f"{name}_stub.sh", tool)
            tool.chmod(0o755)
        for name in ("loader", "sign"):
            shutil.copy(HERE / f"{name}_stub.sh", self.tools)
        around = {
            "BOX": str(self.box),
            "PATH": f"{self.tools}:{os.environ['PATH']}",
            "HERMES_CHARTER_REPOSITORY": f"{self.town.site}/{OWNER}.git",
            "HERMES_CHARTER_BRANCH": "main",
        }
        patch = mock.patch.dict(os.environ, around)
        patch.start()
        self.addCleanup(patch.stop)
        self.busy(0, "running")
        subprocess.run(["bash", str(HERE / "loader_stub.sh")], check=True)
        self.settings = {
            "container": "hermes",
            "data": str(self.data),
            "well_seconds": 0.2,
            "rest_seconds": 0,
            "quiet_seconds": 0,
            "patience_seconds": 60,
            "look_seconds": 0,
        }
        self.var = self.folder / "var"
        self.var.mkdir()
        self.program = self.folder / "program"
        for part, home in HOMES.items():
            shutil.copytree(REPO / home, self.program / part, ignore=shutil.ignore_patterns("__pycache__"))
        for name, home in PAGES.items():
            shutil.copy(REPO / home, self.program / name)

    def guard(self):
        """Returns:
            The watcher as a new start of its program finds it.
        """
        world = World(
            git=self.git,
            github=Github(self.api, self.town.places, ""),
            places=self.town.places,
            box=Box("walle-robot", "home-walle-robot", self.settings),
            program=Program(self.git, self.program),
        )
        return Guard(Trial(world, Store(self.var), self.settings))

    def on(self):
        """Returns:
            The watcher after the owner switched it on; what happened until then is forgotten.
        """
        turn_on(self.guard(), "matrix")
        for trace in ("restarts", "signs", "calls"):
            (self.box / trace).unlink(missing_ok=True)

    def show(self):
        """Returns:
            The live state, pushed to the fork as the job in the box does it.
        """
        fork = Fork(self.git, self.town.places, "key")
        state = self.build()
        fork.show_live(state.commit, fork.heads())
        return state.commit

    def look(self):
        """Returns:
            Nothing; the box did its work and the watcher looks once.
        """
        self.show()
        self.guard().look()

    def full_disk(self):
        """Returns:
            What makes the disk of the Pi take nothing more until it ends: neither the memory nor anything of git.
        """
        call = Git.call

        def reads(store, words, *given, **named):
            if words[0] in WRITES:
                raise GitError(f"git {words[0]}: No space left on device")
            return call(store, words, *given, **named)

        disk = contextlib.ExitStack()
        disk.enter_context(mock.patch("walle_guard.store.os.replace", side_effect=OSError(28, "No space left on device")))
        disk.enter_context(mock.patch.object(Git, "call", reads))
        return disk

    def busy(self, agents, state):
        """Args:
            agents: how many answers Hermes works on.
            state: what he says about himself.
        """
        (self.data / "gateway_state.json").write_text(json.dumps({"gateway_state": state, "active_agents": agents}))

    def after_start(self, script):
        """Args:
            script: what happens in the box at the end of each start of Hermes.
        """
        (self.box / "after-start").write_text(f"{script}\n")

    def numbers(self):
        """Returns:
            Numbers of the pull requests he works with.
        """
        return [number for number, _, _ in Store(self.var)["live"]]

    def loaded(self):
        """Returns:
            The commit Hermes works with.
        """
        return git(self.data / "charter" / ".git", "rev-parse", "HEAD")

    def lines(self, name):
        """Args:
            name: a trace in the box.

        Returns:
            Its lines.
        """
        trace = self.box / name
        return trace.read_text().splitlines() if trace.exists() else []

    def messages(self):
        """Returns:
            Every message the owner got.
        """
        trace = self.box / "messages"
        return trace.read_text().split("\0")[1::2] if trace.exists() else []

    def notes(self):
        """Returns:
            What the owner may want to know, as make grow-status shows it.
        """
        return Store(self.var)["report"]["notes"]
