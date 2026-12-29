from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.household.tv_games._box import BOX

STUBS = Path(__file__).parent / "stubs"

UNIT = {"GAMES_BACKENDS": "drm", "GAMES_SEAT": "noop", "GAMES_SOUND_DEVICE": "default"}


class ScriptCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "bin").mkdir()
        self.environment = {"PATH": f"{self.root / 'bin'}:/usr/bin:/bin", "HOME": str(self.root), "XDG_RUNTIME_DIR": str(self.root)}

    def program(self, name, stand_in):
        path = self.root / name
        shutil.copy(STUBS / f"{stand_in}.sh", path)
        path.chmod(0o755)
        return path

    def copy(self, name, old, new):
        text = (BOX / name).read_text(encoding="utf-8")
        self.assertIn(old, text)
        (self.root / name).write_text(text.replace(old, new), encoding="utf-8")

    def run_script(self, path, *words):
        return subprocess.run(["bash", str(path), *words], env=self.environment, capture_output=True, text=True, check=False, timeout=30)

    def lines(self, name):
        path = self.root / name
        return path.read_text(encoding="utf-8").split() if path.exists() else []


class MenuTest(ScriptCase):
    def setUp(self):
        super().setUp()
        self.environment.update(UNIT, GAMES_CONNECTOR=f"{self.root}/drm/card*-HDMI-A-*")
        self.program("bin/python3", "ok")
        self.program("bin/cage", "cage")

    def connect(self, name, status):
        (self.root / "drm" / name).mkdir(parents=True)
        (self.root / "drm" / name / "status").write_text(f"{status}\n", encoding="ascii")

    def test_the_menu_takes_the_card_the_projector_hangs_on(self):
        self.connect("card0-HDMI-A-1", "disconnected")
        self.connect("card1-HDMI-A-2", "connected")
        done = self.run_script(BOX / "menu.sh")
        self.assertEqual((done.returncode, done.stdout.split()), (0, ["/dev/dri/card1", str(BOX / "session.sh")]), done.stderr)

    def test_no_projector_is_an_error_and_no_black_screen(self):
        self.connect("card0-HDMI-A-1", "disconnected")
        done = self.run_script(BOX / "menu.sh")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn(self.environment["GAMES_CONNECTOR"], done.stderr)

    def test_a_missing_folder_or_game_leaves_the_screen_alone(self):
        self.connect("card0-HDMI-A-1", "connected")
        self.program("bin/python3", "fail")
        done = self.run_script(BOX / "menu.sh")
        self.assertEqual((done.returncode, done.stdout), (1, ""))

    def test_a_missing_setting_is_named(self):
        for key in (*UNIT, "GAMES_CONNECTOR"):
            kept = self.environment.pop(key)
            done = self.run_script(BOX / "menu.sh")
            self.environment[key] = kept
            with self.subTest(key=key):
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(key, done.stderr)


class SessionTest(ScriptCase):
    def setUp(self):
        super().setUp()
        self.menu = self.root / "AppRun"
        self.copy("session.sh", "/opt/walle-tv-games/es-de/AppRun", str(self.menu))
        self.program("stop.sh", "stopped")
        self.program("bin/python3", "checked")

    def run_session(self, menu_ends):
        self.program("AppRun", "app")
        self.environment["MENU_ENDS"] = menu_ends
        return self.run_script(self.root / "session.sh").returncode, len(self.lines("starts"))

    def test_a_menu_that_was_closed_ends_the_session(self):
        self.assertEqual(self.run_session("closed"), (0, 1))

    def test_a_menu_that_crashed_ends_its_game_and_comes_back(self):
        self.assertEqual(self.run_session("crashed_once"), (0, 2))
        self.assertEqual((self.lines("stopped"), self.lines("checked")), (["game"], ["tvgames.menu"]))

    def test_a_menu_that_crashed_stays_away_when_the_games_are_not_safe_any_more(self):
        self.program("bin/python3", "fail")
        self.assertEqual(self.run_session("broken"), (1, 1))

    def test_a_menu_that_never_starts_ends_in_an_error(self):
        self.assertEqual(self.run_session("broken"), (1, 3))

    def test_a_stop_is_no_crash(self):
        self.assertEqual(self.run_session("stopped"), (0, 1))

    def test_a_stop_before_the_menu_started_keeps_it_away(self):
        (self.root / "stop").touch()
        self.assertEqual(self.run_session("closed"), (0, 0))

    def test_a_missing_menu_is_an_error(self):
        done = self.run_script(self.root / "session.sh")
        self.assertEqual(done.returncode, 1)
        self.assertIn(str(self.menu), done.stderr)


class StopTest(ScriptCase):
    def setUp(self):
        super().setUp()
        self.copy("stop.sh", "owner=walle-games", f"owner={os.getuid()}")
        for name in ("pkill", "pidwait"):
            self.program(f"bin/{name}", "own_group")
        self.group = subprocess.Popen(["sleep", "infinity"], process_group=0)
        for clean in (self.group.wait, self.group.kill):
            self.addCleanup(clean)
        self.environment["GROUP"] = str(self.group.pid)

    def start(self, name, deaf, *words):
        """Args:
            name: the name of the program, also what it writes when it ends.
            deaf: how many times it does not hear that it has to end.
            words: what stands behind its name on the command line.
        """
        environment = self.environment | {"DEAF": str(deaf)}
        running = subprocess.Popen([str(self.program(name, "deaf")), *words], env=environment, stdout=subprocess.PIPE, text=True, process_group=self.group.pid)
        for clean in (running.wait, running.stdout.close, running.kill):
            self.addCleanup(clean)
        self.assertEqual(running.stdout.readline(), "on\n")
        return running

    def stop(self, what, *running):
        with subprocess.Popen(["bash", str(self.root / "stop.sh"), what], env=self.environment) as stopping:
            for one in running:
                one.wait(timeout=20)
            return stopping.wait(timeout=20)

    def test_the_game_is_saved_before_the_menu_ends(self):
        menu, game = self.start("AppRun", 0), self.start("game", 0, "tvgames.game")
        self.assertEqual(self.stop("menu", game, menu), 0)
        self.assertEqual(self.lines("ended"), ["game", "AppRun"])
        self.assertTrue((self.root / "stop").exists())

    def test_a_menu_that_missed_the_first_signal_is_asked_again(self):
        self.assertEqual(self.stop("menu", self.start("AppRun", 1)), 0)
        self.assertEqual(self.lines("ended"), ["AppRun"])

    def test_only_the_game_ends_when_the_menu_goes_on(self):
        menu, game = self.start("AppRun", 0), self.start("game", 0, "tvgames.game")
        self.assertEqual(self.stop("game", game), 0)
        self.assertIsNone(menu.poll())
        self.assertFalse((self.root / "stop").exists())

    def test_nothing_to_stop_is_fine_and_an_unknown_word_is_not(self):
        self.assertEqual(self.stop("menu"), 0)
        self.assertEqual(self.stop("all"), 2)


if __name__ == "__main__":
    unittest.main()
