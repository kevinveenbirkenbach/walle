import json
import subprocess
import sys
import time
from itertools import product

from walle_selfcare.memory import option
from walle_selfcare.pi.box import Box

from . import ROOT
from ._rig import Rig

FEEL = ROOT / "inner" / "skills" / "care" / "walle-health-check" / "scripts" / "feel.py"


class Feel(Rig):
    def setUp(self):
        super().setUp()
        self.now = int(time.time())

    def feel(self, *words):
        """Args:
            words: arguments of the script.

        Returns:
            Exit status and standard output.
        """
        done = subprocess.run(
            [sys.executable, str(FEEL), *words],
            capture_output=True,
            text=True,
            check=False,
        )
        return done.returncode, done.stdout

    def path(self):
        """Returns:
            The file the watcher wrote.
        """
        return str(self.root / "run/walle/selfcare.json")

    def test_tells_what_the_watcher_wrote(self):
        self.minute(61.5)
        status, said = self.feel(self.path())
        self.assertEqual(status, 0)
        self.assertIn("61.5", said)
        self.assertIn("3000", said)
        self.assertIn("all sent", said)

    def test_repeats_whether_the_memory_limits_work(self):
        self.minute(50)
        self.assertIn(option.WORKS, self.feel(self.path())[1])
        self.write(option.CONTROLLERS, "cpu\n")
        self.minute(50)
        self.assertIn(option.MISSING, self.feel(self.path())[1])

    def test_understands_a_watcher_that_knows_no_limits(self):
        self.minute(50)
        values = self.look_file()
        del values["limits"]
        self.write("run/walle/selfcare.json", json.dumps(values))
        status, said = self.feel(self.path())
        self.assertEqual(status, 0)
        self.assertIn("memory limits: not told", said)

    def test_tells_of_messages_nobody_took(self):
        self.write("closed/default", "")
        self.minute(71)
        status, said = self.feel(self.path())
        self.assertEqual(status, 0)
        self.assertIn("1 not sent yet", said)

    def test_a_silent_sensor_is_no_number(self):
        (
            self.root / "sys/devices/platform/cooling_fan/hwmon/hwmon3/fan1_input"
        ).unlink()
        self.minute(45)
        status, said = self.feel(self.path())
        self.assertEqual(status, 0)
        self.assertNotIn("None", said)

    def test_says_nothing_about_old_missing_or_broken_values(self):
        self.assertNotEqual(self.feel(self.path())[0], 0)
        self.now -= 600
        self.minute(50)
        self.assertEqual(self.feel(self.path()), (1, ""))
        self.write("run/walle/selfcare.json", "{}")
        self.assertEqual(self.feel(self.path()), (1, ""))
        self.assertEqual(self.feel()[0], 2)


class SharedState(Rig):
    def test_muted_and_guest_win_over_hot(self):
        for state in ("muted", "guest"):
            self.write("run/walle/state.json", json.dumps({"state": state}))
            self.minute(75)
            self.assertEqual(self.shown()["state"], state)

    def test_nothing_is_written_while_the_mute_file_exists(self):
        self.write("run/walle/state.json", json.dumps({"state": "idle"}))
        self.write("run/walle/mute", "guest-mode")
        self.minute(75)
        self.assertEqual(self.shown()["state"], "idle")
        (self.root / "run/walle/mute").unlink()
        self.minute(75)
        self.assertEqual(self.shown()["state"], "hot")

    def test_heat_says_so_when_nobody_has_looked_for_guests(self):
        for before, looked in ((None, False), ("{", False), ('{"state": "idle"}', True)):
            with self.subTest(before=before):
                (self.root / "run/walle/state.json").unlink(missing_ok=True)
                if before is not None:
                    self.write("run/walle/state.json", before)
                for hot, state in ((True, "hot"), (False, "idle")):
                    Box("walle", "default").tell(hot, "2026-01-01T00:00:00Z", {})
                    self.assertEqual(self.shown()["state"], state)
                    self.assertEqual("why" not in self.shown(), looked)

    def test_what_he_does_with_people_stays_visible_while_he_is_hot(self):
        for state in ("listening", "thinking", "speaking"):
            self.write("run/walle/state.json", json.dumps({"state": state}))
            self.minute(75)
            self.assertEqual(self.shown()["state"], state)

    def late(self, turn, name, text):
        """Args:
            turn: right before this change of the shared state it happens.
            name: state.json or mute.
            text: what somebody else writes into it.
        """
        self.write("moves", "")
        self.write(f"meanwhile/{turn}/{name}", text)

    def show(self, hot):
        """Args:
            hot: True to show hot over idle, False to take his own hot back.

        Returns:
            The state other services see afterwards.
        """
        begin = {"state": "idle" if hot else "hot", "by": "selfcare"}
        self.write("run/walle/state.json", json.dumps(begin))
        Box("walle", "default").tell(hot, "2026-01-01T00:00:00Z", {})
        return self.shown()["state"]

    def test_who_writes_in_the_same_moment_is_not_overwritten(self):
        for turn, hot, state in product(
            (1, 2, 3), (True, False), ("guest", "muted", "listening")
        ):
            with self.subTest(turn=turn, hot=hot, state=state):
                self.late(turn, "state.json", json.dumps({"state": state}))
                shown = self.show(hot)
                waits = self.root / f"meanwhile/{turn}/state.json"
                self.assertEqual(shown == state, not waits.exists())
                self.assertFalse(turn == 1 and waits.exists())
                waits.unlink(missing_ok=True)

    def test_a_guest_stays_even_when_a_third_service_writes(self):
        self.late(2, "state.json", json.dumps({"state": "idle", "by": "voice"}))
        self.late(1, "state.json", json.dumps({"state": "guest"}))
        self.assertEqual(self.show(True), "guest")

    def test_a_mute_in_the_same_moment_leaves_the_state_alone(self):
        self.late(1, "mute", "")
        self.assertEqual(self.show(True), "idle")

    def test_hot_comes_after_muted_ends(self):
        self.write("run/walle/state.json", json.dumps({"state": "muted"}))
        self.minute(75)
        self.write("run/walle/state.json", json.dumps({"state": "idle"}))
        self.minute(75)
        self.assertEqual(self.shown()["state"], "hot")

    def test_a_state_of_somebody_else_is_not_taken_back(self):
        self.minute(75)
        for state, by in (("speaking", "voice"), ("hot", "somebody")):
            other = {"state": state, "since": "2026-01-01T00:00:00Z", "by": by}
            self.write("run/walle/state.json", json.dumps(other))
            self.minute(60)
            self.assertEqual(self.shown(), other)

    def test_every_minute_brings_fresh_values_into_the_box(self):
        self.minute(61.5)
        self.assertEqual(
            json.loads(self.read("run/walle/selfcare.json"))["temperature"], 61.5
        )
