import shutil
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

from walle_grow.rules import PLACE, read

from tests.pi.grow import REPO

SKILL = Path(PLACE).parent


class OnePlace(unittest.TestCase):
    def test_no_value_of_the_places_stands_a_second_time_in_the_settings_of_the_pi(self):
        places, settings = (
            tomllib.loads((REPO / page).read_text(encoding="utf-8")) for page in (SKILL / "places.toml", "scripts/pi/grow/settings.toml")
        )
        self.assertEqual(set(), places.keys() & settings.keys())

    def test_the_real_rules_can_be_read_and_name_only_what_is_there(self):
        rules = read((REPO / PLACE).read_text(encoding="utf-8"))
        skills = {page.parent.name for page in (REPO / "inner/skills").rglob("SKILL.md")}
        self.assertEqual(set(), rules.protected.keys() - skills)
        there = [*rules.workflows, *rules.folders, *(place for places in rules.protected.values() for place in places)]
        self.assertEqual([], [place for place in there if not (REPO / place).exists()])


class Journey(unittest.TestCase):
    def setUp(self):
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        shutil.copy(REPO / "tests/pi/grow/journey/needed.sh", self.room)
        self.git("init", "--quiet", "--initial-branch=main")
        self.git("commit", "--quiet", "--allow-empty", "--message=Start")

    def git(self, *words):
        """Args:
            words: arguments of git.
        """
        own = ["-c", "user.name=somebody", "-c", "user.email=somebody@localhost", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", *own, *words], cwd=self.room, check=True)

    def needed(self, path):
        """Args:
            path: the one file a change touches.

        Returns:
            Whether the journey runs for it.
        """
        page = self.room / path
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text("x\n")
        self.git("add", path)
        self.git("commit", "--quiet", f"--message={path}")
        return subprocess.run(["bash", "needed.sh"], cwd=self.room, check=True, capture_output=True, text=True).stdout

    def test_it_runs_when_one_of_its_parts_changes_and_only_then(self):
        parts = (SKILL, "scripts/pi/grow", "scripts/pi/remote/household/grow", "tests/pi/grow")
        self.assertEqual(["needed=true\n"] * 4, [self.needed(f"{part}/x") for part in parts])
        self.assertEqual("needed=true\n", self.needed(".github/workflows/tests.yml"))
        self.assertEqual("needed=false\n", self.needed("docs/x"))
