import json
import os
import shutil
import stat
import tempfile
import time
import unittest
from pathlib import Path

from walle_cozmo.house import House
from walle_cozmo.settings import parse

from scripts.household.voice import state
from scripts.household.voice.sound import alone

GUEST = '{"state": "guest", "since": "2026-12-24T18:00:00Z", "by": "walle-guest"}'


class Home(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.run_dir = self.path / "run"
        for name in ("run", "keep", "bin"):
            (self.path / name).mkdir()
        self.file = self.run_dir / "state.json"
        self.voice = self.path / "walle-voice.service"
        self.logs = []
        self.now = 100.0
        self.guest_mode("ok")
        self.keeper = self.new_keeper()
        self.cozmo = House(parse(self.cozmo_settings(), "test"))

    def cozmo_settings(self):
        return {
            "state_file": str(self.file), "mute_file": str(self.run_dir / "mute"), "robot_host": "127.0.0.1", "robot_port": 5551,
            "callers": ["test"], "quiet_from": "23:00", "quiet_to": "08:00", "timezone": "UTC",
            "speech_url": "http://127.0.0.1/", "speech_model": "test", "speech_voice": "test",
        }

    def new_keeper(self):
        sheet = alone.Sheet(self.run_dir, state.now, self.voice)
        mute = state.Mute(sheet, self.path / "keep")
        keeper = alone.Keeper(sheet, mute, alone.Guests((str(self.path / "bin/walle-guest"), "absent"), lambda: self.now), self.logs.append)
        self.addCleanup(keeper.guests.end)
        keeper.begin()
        return keeper

    def guest_mode(self, stand_in):
        program = self.path / "bin/walle-guest"
        program.unlink(missing_ok=True)
        shutil.copy(Path(__file__).parent / "stubs" / f"{stand_in}.sh", program)
        program.chmod(stat.S_IRWXU)

    def answered(self):
        self.keeper.step()
        end = time.monotonic() + 10
        while self.keeper.guests.process is not None and time.monotonic() < end:
            time.sleep(0.01)
            self.keeper.step()

    def later(self, seconds):
        self.now += seconds
        self.answered()

    def shown(self):
        return json.loads(self.file.read_text())["state"]

    def camera_opens(self):
        return self.cozmo.camera_refusal() == ""

    def age(self, seconds):
        then = time.time() - seconds
        os.utime(self.run_dir / "mute-guard", (then, then))
