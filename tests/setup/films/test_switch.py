import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
STAND_IN = Path(__file__).with_name("programs") / "computer.sh"


class SwitchTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.programs = self.home / "programs"
        self.programs.mkdir()
        for name in ("docker", "nvidia-smi", "systemctl", "journalctl"):
            shutil.copy(STAND_IN, self.programs / name)
            (self.programs / name).chmod(0o755)

    def make(self, *words, **more):
        """Args:
            words: for make.
            more: further variables, HAS_GPU, STUCK, RUNNING and BUILT for the stand-in.
        """
        environment = os.environ | {
            "HOME": str(self.home), "CALLS": str(self.home / "calls"), "HAS_GPU": "", "BUILT": "sha256:only",
            "PATH": f"{self.programs}{os.pathsep}{os.environ['PATH']}",
        }
        return subprocess.run(["make", "-s", *words], cwd=ROOT, env=environment | more, capture_output=True, text=True, check=False)

    def films_on(self, has_gpu, **more):
        return self.make("films-on", f"FOLDER={self.home}/render", HAS_GPU=has_gpu, **more)

    def removed(self):
        calls = (self.home / "calls").read_text(encoding="utf-8").splitlines()
        return [call.split()[-1] for call in calls if call.startswith("docker image rm sha256:")]

    def active(self):
        """Returns:
            The units that the calls to systemctl leave switched on.
        """
        units = set()
        for call in (self.home / "calls").read_text(encoding="utf-8").splitlines():
            words = call.split()
            if words[:3] == ["systemctl", "--user", "enable"]:
                units.add(words[-1])
            elif words[:3] in (["systemctl", "--user", "disable"], ["systemctl", "--user", "stop"]):
                units.discard(words[-1])
        return units

    def left(self):
        return {path.name for path in self.home.iterdir()} - {"programs", "calls"}

    def images(self):
        """Returns:
            The names of the images that the calls to docker leave behind.
        """
        names = set()
        for call in (self.home / "calls").read_text(encoding="utf-8").splitlines():
            words = call.split()
            if words[:3] == ["docker", "build", "--tag"]:
                names.add(words[3])
            elif words[:2] == ["docker", "tag"]:
                names.add(words[-1])
            elif words[:3] == ["docker", "image", "rm"]:
                names.remove(words[-1])
        return names

    def test_the_name_of_the_trial_never_stays_behind(self):
        for has_gpu, left in (("", set()), ("yes", {"walle-films"})):
            with self.subTest(has_gpu=has_gpu):
                self.films_on(has_gpu)
                self.assertEqual(self.images(), left)
                (self.home / "calls").unlink()

    def test_the_image_of_the_last_version_goes_and_the_present_one_stays(self):
        for built, gone in (("sha256:one", []), ("sha256:one", []), ("sha256:two", ["sha256:one"])):
            done = self.films_on("yes", BUILT=built)
            self.assertEqual((done.returncode, self.removed()), (0, gone), done.stderr)
        self.films_on("", BUILT="sha256:three")
        self.assertEqual(self.removed(), ["sha256:one"])

    def test_an_old_image_to_which_the_owner_gave_a_name_stays(self):
        self.films_on("yes", BUILT="sha256:one")
        environment = os.environ | {"CALLS": str(self.home / "calls")}
        subprocess.run([str(self.programs / "docker"), "tag", "walle-films", "walle-films:good"], env=environment, check=True)
        self.assertEqual(self.films_on("yes", BUILT="sha256:two").returncode, 0)
        self.assertEqual(self.removed(), [])

    def test_an_old_image_that_still_makes_a_film_stops_nothing_and_is_named(self):
        self.films_on("yes", BUILT="sha256:one")
        done = self.films_on("yes", BUILT="sha256:two", STUCK="yes")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("docker image rm sha256:one", done.stderr)

    def test_off_ends_the_looks_and_the_running_film_and_keeps_the_pieces(self):
        self.films_on("yes")
        self.assertEqual(self.active(), {"walle-films.timer"})
        piece = self.home / ".local/state/walle-films/2026-12-26_probe/pieces/0000001.h264"
        piece.parent.mkdir(parents=True)
        piece.touch()
        done = self.make("films-off", RUNNING="4711")
        self.assertEqual(done.returncode, 0, done.stderr)
        calls = (self.home / "calls").read_text(encoding="utf-8").splitlines()
        self.assertEqual(self.active(), set())
        self.assertIn("systemctl --user stop walle-films.service", calls)
        self.assertEqual(calls[-1], "docker kill 4711")
        self.assertTrue(piece.is_file())

    def test_off_without_a_running_film_kills_nothing(self):
        done = self.make("films-off")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("kill", (self.home / "calls").read_text(encoding="utf-8"))

    def test_status_shows_the_next_look_and_the_last_lines(self):
        done = self.make("films-status")
        self.assertEqual((done.returncode, done.stdout.splitlines()), (0, ["the next look", "the last lines"]), done.stderr)

    def calls_that_name_the_image_of_the_station(self):
        calls = (self.home / "calls").read_text(encoding="utf-8").splitlines()
        return [
            call for call in calls
            if call.split()[:4] == ["docker", "build", "--tag", "walle-films"]
            or (call.split()[:2] == ["docker", "tag"] and call.split()[-1] == "walle-films")
        ]

    def test_a_new_image_that_cannot_use_the_card_never_gets_the_name_of_the_station(self):
        self.assertNotEqual(self.films_on("").returncode, 0)
        self.assertEqual(self.calls_that_name_the_image_of_the_station(), [])

    def test_a_docker_without_the_graphics_card_switches_nothing_on(self):
        done = self.films_on("")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("install the NVIDIA Container Toolkit", done.stderr)
        self.assertEqual(self.left(), set())
        self.assertNotIn("systemctl", (self.home / "calls").read_text(encoding="utf-8"))

    def test_an_image_that_cannot_be_removed_hides_no_advice(self):
        done = self.make("films-on", f"FOLDER={self.home}/render", STUCK="yes")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("install the NVIDIA Container Toolkit", done.stderr)
        self.assertIn("docker image rm walle-films:next", done.stderr)

    def test_a_docker_with_the_graphics_card_switches_the_station_on(self):
        done = self.films_on("yes")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("systemctl --user enable --now walle-films.timer", (self.home / "calls").read_text(encoding="utf-8"))
        self.assertEqual(len(self.calls_that_name_the_image_of_the_station()), 1)
        self.assertTrue((self.home / ".local/share/walle-films/box/Dockerfile").is_file())


if __name__ == "__main__":
    unittest.main()
