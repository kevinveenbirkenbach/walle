import json
import time
import unittest

from walle_selfcare.pi import heat
from walle_selfcare.shell import CommandError

from ._machine import ILL
from ._rig import Rig, example

POWER_OFF = "systemctl poweroff"
PAUSED = "paused\tUp 2 hours (Paused)"


class WarmDay(Rig):
    def test_goes_up_and_down_through_all_steps(self):
        day = [60, 69, 71, 75, 79, 82, 77, 74, 72, 68, 64, 60]
        states, naps, told = [], [], []
        for degrees in day:
            told += self.minute(degrees)
            naps.append(self.container("ollama"))
            states.append(self.shown()["state"] if self.has_state() else None)
        rest = ["running"] * 4 + ["paused"] * 4 + ["running"] * 4
        self.assertEqual(naps, rest)
        self.assertEqual(states, [None] * 2 + ["hot"] * 8 + ["idle"] * 2)
        self.assertEqual(len(told), 2)
        self.assertEqual(self.read("models"), "")
        self.assertEqual(self.container("homeassistant"), "running")
        self.assertEqual(self.calls(POWER_OFF), [])

    def has_state(self):
        """Returns:
            True once a state was ever shown in the box.
        """
        return (self.root / "run/walle/state.json").exists()

    def test_switches_off_only_after_two_minutes_too_hot(self):
        self.minute(80)
        self.minute(85)
        self.minute(86)
        self.assertEqual(self.calls(POWER_OFF), [])
        told = self.minute(86)
        self.assertEqual(len(self.calls(POWER_OFF)), 1)
        self.assertEqual(len(told), 1)
        self.assertIn("button", told[0])
        self.assertIn("make unlock", told[0])
        self.assertEqual(self.container("ollama"), "running")
        store = self.store()
        self.assertEqual(store.goodbye(store.last()["boot"])["cause"], "heat")

    def test_every_shutdown_is_told_even_twice_in_an_hour(self):
        for boot in ("b" * 32, "c" * 32):
            self.start_again(boot)
            for _ in range(3):
                self.minute(85)
        self.assertEqual(len([t for t in self.messages() if "button" in t]), 2)

    def test_one_cooler_minute_starts_the_two_minutes_again(self):
        for degrees in (85, 85, 83, 85, 85):
            self.minute(degrees)
        self.assertEqual(self.calls(POWER_OFF), [])

    def test_a_failed_shutdown_is_tried_again(self):
        self.write("broken/systemctl", "")
        self.minute(85)
        self.minute(85)
        for _ in range(2):
            with self.assertRaises(CommandError):
                self.minute(85)
        self.assertEqual(len(self.calls(POWER_OFF)), 2)
        self.assertEqual(len([t for t in self.messages() if "button" in t]), 1)

    def test_warm_alone_puts_the_local_models_away(self):
        self.minute(71)
        self.assertEqual(self.read("models"), "")
        self.assertEqual(self.container("ollama"), "running")

    def test_a_model_that_comes_back_while_he_is_warm_is_put_away_again(self):
        model = "qwen:4b abc 3GB\n"
        for degrees, left in ((71, ""), (71, ""), (60, model)):
            self.write("models", model)
            self.minute(degrees)
            self.assertEqual(self.read("models"), left)

    def test_tells_only_what_he_really_paused(self):
        self.write("broken/docker-pause", "")
        (told,) = self.minute(79)
        self.assertNotIn("ollama", told)
        self.assertEqual(self.felt()["resting"], [])
        (self.root / "broken/docker-pause").unlink()
        self.minute(79)
        self.assertEqual(self.felt()["resting"], ["ollama"])

    def felt(self):
        """Returns:
            What the skill in the box can read.
        """
        return json.loads(self.read("run/walle/selfcare.json"))


class Steps(unittest.TestCase):
    def after(self, readings):
        """Args:
            readings: pairs of seconds since the start and degrees.

        Returns:
            The step he is on after them.
        """
        state = heat.begin()
        for up, degrees in readings:
            state = heat.advance(state, degrees, up, example("pi")["heat"])
        return state["step"]

    def test_too_hot_needs_two_whole_minutes_that_he_felt(self):
        for readings in (
            ((0, 85), (90, 85)),
            ((0, 85), (60, None), (120, 85)),
            ((0, 85), (60, 85), (3600, 85)),
        ):
            with self.subTest(readings):
                self.assertEqual(self.after(readings), heat.HOT)

    def test_an_early_timer_and_a_slow_run_do_not_delay_the_shutdown(self):
        for readings in (((0, 85), (61, 85), (118, 85)), ((0, 85), (200, 85))):
            with self.subTest(readings):
                self.assertEqual(self.after(readings), heat.TOO_HOT)


class Jumping(Rig):
    def test_a_value_around_a_limit_causes_one_action(self):
        for turn in range(20):
            self.minute(79 if turn % 2 else 77)
        self.assertEqual(len(self.calls("box docker pause")), 1)
        self.assertEqual(self.calls("box docker unpause"), [])
        self.assertEqual(len(self.messages()), 2)

    def test_warm_again_and_again_is_told_once_an_hour(self):
        told = [len(self.minute(71 if turn % 2 else 64)) for turn in range(120)]
        self.assertEqual(sum(told[:60]), 1)
        self.assertEqual(sum(told), 2)


class OnlyWarns(Rig):
    def test_does_nothing_but_tell(self):
        self.config["act"] = False
        self.write("containers/homeassistant", ILL)
        for degrees in (60, 72, 79, 85, 85, 85, 85):
            self.minute(degrees)
        done = [c for c in self.calls("box docker") if "docker ps" not in c]
        self.assertEqual(done, [])
        self.assertEqual(self.calls(POWER_OFF), [])
        self.assertEqual(self.shown()["state"], "hot")
        self.assertGreaterEqual(len(self.messages()), 3)

    def test_leaves_alone_what_somebody_paused_before_he_came(self):
        for act in (False, True):
            with self.subTest(act=act):
                (self.root / "var/values.db").unlink(missing_ok=True)
                self.config["act"] = act
                self.write("containers/ollama", PAUSED)
                for degrees in (50, 79, 50):
                    self.minute(degrees)
                self.assertEqual(self.container("ollama"), "paused")

    def test_a_lost_memory_is_no_reason_to_wake_anything(self):
        self.config["act"] = False
        self.minute(50)
        self.write("containers/ollama", PAUSED)
        self.write("var/values.db", "no database " * 1000)
        self.minute(50)
        self.assertEqual(self.container("ollama"), "paused")

    def test_wakes_what_he_paused_while_he_still_acted(self):
        self.minute(79)
        self.config["act"] = False
        self.minute(79)
        self.assertEqual(self.container("ollama"), "running")


class Killed(Rig):
    def test_the_next_run_goes_on_and_nothing_stays_paused(self):
        self.write("hang/pause", "")
        self.set_temperature(79)
        with self.start_program("watch") as program:
            self.wait_for("hangs")
            program.kill()
        self.assertEqual(self.container("ollama"), "paused")
        (self.root / "hang/pause").unlink()
        self.minute(79)
        self.assertEqual(self.container("ollama"), "paused")
        self.minute(60)
        self.assertEqual(self.container("ollama"), "running")

    def test_a_kill_and_a_restart_leave_nothing_paused(self):
        self.write("hang/pause", "")
        self.set_temperature(79)
        with self.start_program("watch") as program:
            self.wait_for("hangs")
            program.kill()
        self.start_again("c" * 32)
        self.minute(60)
        self.assertEqual(self.container("ollama"), "running")

    def test_a_lost_memory_leaves_nothing_paused(self):
        self.minute(79)
        self.write("var/values.db", "no database " * 1000)
        self.minute(60)
        self.assertEqual(self.container("ollama"), "running")

    def test_a_failed_wake_is_tried_again(self):
        self.minute(79)
        self.write("broken/docker", "")
        self.minute(60)
        self.assertEqual(self.container("ollama"), "paused")
        (self.root / "broken/docker").unlink()
        self.minute(60)
        self.assertEqual(self.container("ollama"), "running")

    def wait_for(self, name):
        """Args:
            name: file the stand-in writes once it hangs.
        """
        end = time.monotonic() + 20
        while not (self.root / name).exists():
            self.assertLess(time.monotonic(), end, f"{name} never came")
            time.sleep(0.02)


class Backups(Rig):
    RUNS = "svc-bkp-volume-2-local.service loaded activating start start Backup\n"

    def test_nothing_is_paused_while_a_backup_runs_in_the_box(self):
        self.write("backup-box", self.RUNS)
        self.minute(79)
        self.assertEqual(self.container("ollama"), "running")

    def test_a_backup_wakes_what_he_paused(self):
        self.minute(79)
        self.write("backup", self.RUNS)
        self.minute(79)
        self.assertEqual(self.container("ollama"), "running")

    def test_every_backup_of_the_household_is_asked_for(self):
        self.minute(79)
        (asked,) = self.calls("systemctl list-units")
        self.assertTrue({"svc-bkp-*", "walle-backup*"} <= set(asked.split()))

    def test_a_backup_he_cannot_see_counts_as_running(self):
        self.write("broken/systemctl", "")
        self.minute(79)
        self.assertEqual(self.container("ollama"), "running")

    def test_a_backup_container_counts_too(self):
        self.write("containers/nightly-backup", "running\tUp 3 minutes")
        self.minute(79)
        self.assertEqual(self.container("ollama"), "running")


class NoSensor(Rig):
    def test_a_dead_sensor_keeps_the_step_and_is_told(self):
        self.minute(79)
        self.write("sys/class/thermal/thermal_zone0/temp", "")
        self.assertEqual(self.finish("watch")[0], 0)
        self.assertEqual(len(self.messages()), 1)
        for _ in range(3):
            self.pass_time(60)
            self.finish("watch")
        self.assertEqual(self.container("ollama"), "paused")
        self.assertEqual(self.store().last()["step"], heat.HOT)
        self.assertIsNone(self.store().last()["temperature"])
        self.assertEqual(len(self.messages()), 2)
