import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class TestCameraReadiness(unittest.TestCase):
    def test_missing_state_names_provider_without_creating_state(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / "state.json"
            config = Path(folder) / "settings.json"
            config.write_text(json.dumps({
                "state_file": str(state), "mute_file": str(state.parent / "mute"),
                "robot_host": "127.0.0.1", "robot_port": 5551, "callers": ["test"],
                "quiet_from": "23:00", "quiet_to": "08:00", "timezone": "UTC",
                "speech_url": "http://127.0.0.1/", "speech_model": "test", "speech_voice": "test",
            }))
            result = subprocess.run(
                [sys.executable, "-m", "walle_cozmo.house", str(config)],
                cwd=Path(__file__).resolve().parents[3] / "scripts/agent/cozmo",
                capture_output=True, text=True, check=True,
            )
            self.assertIn("walle-voice.service", result.stdout)
            self.assertFalse(state.exists())
            for value in ("guest", "muted", [], "idle"):
                state.write_text(json.dumps({"state": value}))
                check = subprocess.run(result.args, cwd=Path(__file__).resolve().parents[3] / "scripts/agent/cozmo",
                                       capture_output=True, text=True, check=True)
                self.assertEqual(bool(check.stdout), value != "idle")
                self.assertNotIn("guests", check.stdout)
