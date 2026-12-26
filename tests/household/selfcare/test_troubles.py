import json
from uuid import uuid4

from walle_selfcare.pi.words import HOME as NOBODY_HOME
from walle_selfcare.pi.words import NO_CHAT
from walle_selfcare.pi.words import ROUTER as ROUTER_GONE

from scripts.household.screen.control import CARD_LIMIT

from ._machine import HEALTHY, ILL, ROUTER, SECOND
from ._rig import Rig

RESTARTS = "box docker restart homeassistant"
STARTING = "running\tUp 1 second (health: starting)"
FAN = "sys/devices/platform/cooling_fan/hwmon/hwmon3/fan1_input"
MOBILE = (
    "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n"
    "usb0\t00000000\t016433C6\t0003\t0\t0\t200\t00000000\n"
)


class IllContainer(Rig):
    def setUp(self):
        super().setUp()
        self.write("containers/homeassistant", ILL)

    def test_waits_longer_each_time_and_then_tells_once(self):
        tries, told = [], []
        for minute in range(90):
            before = len(self.calls(RESTARTS))
            told += [minute] * len(self.minute(50))
            if len(self.calls(RESTARTS)) > before:
                tries.append(minute)
        first, second = tries[1] - tries[0], tries[2] - tries[1]
        self.assertEqual(len(tries), 3)
        self.assertLess(first, second)
        self.assertEqual(len(told), 1)
        self.assertGreater(told[0] - tries[2], second)

    def test_a_restart_that_helps_is_not_told(self):
        self.write("after-restart", HEALTHY)
        told = [text for _ in range(30) for text in self.minute(50)]
        self.assertEqual(told, [])
        self.assertEqual(len(self.calls(RESTARTS)), 1)

    def test_a_short_recovery_does_not_start_the_waits_again(self):
        self.write("after-restart", HEALTHY)
        for _ in range(4):
            self.minute(50)
            self.write("containers/homeassistant", ILL)
        self.assertEqual(len(self.calls(RESTARTS)), 1)

    def test_waits_while_a_backup_runs_or_while_he_is_warm(self):
        self.write("backup", "svc-bkp-x.service loaded activating start start x\n")
        self.minute(50)
        self.write("backup", "")
        self.minute(71)
        self.assertEqual(self.calls(RESTARTS), [])
        self.minute(50)
        self.assertEqual(len(self.calls(RESTARTS)), 1)

    def test_a_container_that_does_not_come_back_is_told(self):
        self.write("after-restart", "exited\tExited (1) 1 second ago")
        told = [text for _ in range(90) for text in self.minute(50)]
        self.assertEqual(len(told), 1)

    def test_a_third_restart_that_helps_is_not_told(self):
        self.config["containers"]["waits"] = [1, 2, 3]
        told = []
        for _ in range(20):
            told += self.minute(50)
            if len(self.calls(RESTARTS)) == 2:
                self.write("after-restart", HEALTHY)
        self.assertEqual(len(self.calls(RESTARTS)), 3)
        self.assertEqual(told, [])

    def test_a_container_that_falls_over_again_and_again_is_told_once(self):
        loop = ("restarting\tRestarting (1) 2 seconds ago", STARTING)
        self.write("after-restart", loop[0])
        self.config["containers"]["waits"] = [1, 2, 3]
        told = []
        for minute in range(75):
            told += self.minute(50)
            if self.calls(RESTARTS):
                self.write("containers/homeassistant", loop[minute % 2])
        self.assertEqual(len(self.calls(RESTARTS)), 3)
        self.assertEqual(len(told), 1)

    def test_a_container_stopped_after_it_ran_again_stays_stopped(self):
        for back in (HEALTHY, ILL):
            with self.subTest(back):
                self.write("after-restart", back)
                self.write("containers/homeassistant", ILL)
                self.pass_time(4 * 3600)
                self.start_again(uuid4().hex)
                self.minute(50)
                self.minute(50)
                before = len(self.calls(RESTARTS))
                self.write(
                    "containers/homeassistant", "exited\tExited (0) 1 second ago"
                )
                for _ in range(20):
                    self.minute(50)
                self.assertEqual(len(self.calls(RESTARTS)), before)

    def test_a_container_stopped_before_he_saw_it_run_again_stays_stopped(self):
        for code in (0, 143):
            with self.subTest(code=code):
                self.start_again(uuid4().hex)
                self.write("containers/homeassistant", ILL)
                self.write("after-restart", f"exited\tExited ({code}) 1 second ago")
                before = len(self.calls(RESTARTS))
                for _ in range(20):
                    self.assertEqual(self.minute(50), [])
                self.assertEqual(len(self.calls(RESTARTS)) - before, 1)

    def test_a_container_that_is_missing_now_and_then_keeps_its_tries(self):
        self.config["containers"]["waits"] = [1, 2, 3]
        place, away = self.root / "containers/homeassistant", self.root / "away"
        told = []
        for _ in range(12):
            self.write("containers/homeassistant", ILL)
            told += self.minute(50)
            place.rename(away)
            told += self.minute(50)
        self.assertEqual(len(self.calls(RESTARTS)), 3)
        self.assertEqual(len(told), 1)

    def test_a_container_that_is_gone_for_good_is_forgotten(self):
        self.minute(50)
        self.assertEqual(len(self.calls(RESTARTS)), 1)
        (self.root / "containers/homeassistant").unlink()
        for _ in range(self.config["containers"]["well_minutes"] + 2):
            self.minute(50)
        self.write("containers/homeassistant", ILL)
        self.minute(50)
        self.assertEqual(len(self.calls(RESTARTS)), 2)
        self.assertEqual(self.store().get("care")["homeassistant"]["tries"], 1)

    def test_tries_he_only_imagined_do_not_count_once_he_acts(self):
        self.config["act"] = False
        self.config["containers"]["waits"] = [1, 2, 3]
        for _ in range(10):
            self.minute(50)
        self.assertEqual(self.calls(RESTARTS), [])
        self.config["act"] = True
        self.pass_time(3600)
        told = [text for _ in range(10) for text in self.minute(50)]
        self.assertEqual(len(self.calls(RESTARTS)), 3)
        self.assertEqual(len(told), 1)

    def test_a_second_ill_container_is_told_an_hour_later(self):
        self.config["containers"]["waits"] = [1, 2, 3]
        told = [text for _ in range(10) for text in self.minute(50)]
        self.write("containers/ollama", ILL)
        told += [text for _ in range(65) for text in self.minute(50)]
        self.assertEqual(len(told), 2)
        self.assertNotIn("ollama", told[0])
        self.assertIn("ollama", told[1])

    def test_names_the_box_makes_up_bring_no_flood_and_no_link(self):
        self.config["act"] = False
        self.config["containers"]["waits"] = [1]
        told = []
        for minute in range(65):
            self.write(f"containers/call-{minute}.evil.example.org", ILL)
            old = self.root / f"containers/call-{minute - 5}.evil.example.org"
            old.unlink(missing_ok=True)
            told += self.minute(50)
        self.assertLessEqual(len(told), 2)
        self.assertNotRegex("".join(told), r"evil\.example")

    def test_a_container_somebody_stopped_is_left_alone(self):
        self.write("containers/homeassistant", "exited\tExited (0) 2 hours ago")
        self.minute(50)
        self.assertEqual(self.calls(RESTARTS), [])


class Body(Rig):
    def minutes(self, count, degrees):
        """Args:
            count: number of runs.
            degrees: temperature in all of them.

        Returns:
            All messages in that time.
        """
        return [text for _ in range(count) for text in self.minute(degrees)]

    def test_a_fan_that_stands_still_while_it_is_hot(self):
        self.write(FAN, "0\n")
        self.assertEqual(self.minutes(5, 45), [])
        self.assertEqual(len(self.minutes(5, 65)), 1)

    def test_a_fan_must_stand_still_for_two_whole_minutes(self):
        self.write(FAN, "0\n")
        self.minutes(1, 65)
        self.pass_time(30)
        self.assertEqual(self.minutes(1, 65), [])
        self.assertEqual(len(self.minutes(1, 65)), 1)

    def test_a_fan_the_firmware_never_saw(self):
        (self.root / FAN).unlink()
        self.assertEqual(len(self.minutes(5, 65)), 1)
        self.config["fan"]["fitted"] = False
        self.pass_time(7200)
        self.minutes(1, 50)
        self.assertEqual(self.minutes(5, 65), [])

    def test_low_voltage_names_the_right_power_supply(self):
        self.write("throttled", "0x50005\n")
        told = self.minutes(3, 50)
        self.assertEqual(len(told), 1)
        self.assertIn("27 W", told[0])

    def test_no_word_about_a_slowdown_because_of_heat_alone(self):
        self.write("throttled", "0xe0008\n")
        self.assertEqual(self.minutes(3, 50), [])

    def test_little_memory_and_a_disk_with_errors(self):
        self.write("proc/meminfo", "MemTotal: 1000 kB\nMemAvailable: 30 kB\n")
        self.write("btrfs", "[/dev/sda].corruption_errs  2\n")
        self.assertEqual(len(self.minutes(8, 50)), 2)

    def test_a_disk_that_gets_worse_is_told_again(self):
        self.write("btrfs", "[/dev/sda].corruption_errs  1\n")
        self.assertEqual(len(self.minutes(70, 50)), 1)
        self.write("btrfs", "[/dev/sda].corruption_errs  500\n")
        self.assertEqual(len(self.minutes(70, 50)), 1)

    def test_a_disk_that_does_not_tell_its_errors_is_told_and_is_no_healthy_disk(self):
        self.write("broken/btrfs", "")
        self.assertEqual(len(self.minutes(30, 50)), 1)
        self.assertIsNone(self.store().last()["disk_errors"])

    def test_a_box_that_does_not_answer_is_told_once(self):
        self.write("broken/docker", "")
        self.assertEqual(self.minutes(3, 50), [])
        self.assertEqual(len(self.minutes(30, 50)), 1)

    def test_messages_nobody_takes_are_named_in_the_room_without_the_trouble(self):
        self.config["network"]["say"] = ["speak"]
        self.write("late/default", "")
        self.write("throttled", "0x50005\n")
        self.minutes(5, 50)
        self.assertEqual(self.calls("box speak"), [])
        self.minutes(30, 50)
        self.assertEqual(self.calls("box speak"), [f"box speak {NO_CHAT}"])

    def test_a_slow_telegram_does_not_get_the_same_message_every_minute(self):
        self.config["message"] |= {"kind": "telegram", "room": "123"}
        self.write("late/default", "")
        self.write("throttled", "0x50005\n")
        self.assertEqual(len(self.minutes(5, 50)), 1)
        (self.root / "late/default").unlink()
        self.assertEqual(len(self.minutes(10, 50)), 1)

    def test_what_he_shows_on_the_wall_fits_a_card(self):
        for text in (NOBODY_HOME, ROUTER_GONE, NO_CHAT):
            self.assertLessEqual(len(text), CARD_LIMIT)

    def test_a_full_disk(self):
        self.config["disk"]["full_percent"] = 0
        self.assertEqual(len(self.minutes(3, 50)), 1)


class Router(Rig):
    def setUp(self):
        super().setUp()
        self.config["network"] |= {"ways": ["default", "wlan0"], "router": ROUTER}
        self.write(f"gone/{ROUTER}", "")

    def test_a_mobile_way_does_not_hide_that_the_router_is_gone(self):
        (self.root / "gone" / ROUTER).unlink()
        self.assertEqual([text for _ in range(8) for text in self.minute(50)], [])
        self.write("proc/net/route", MOBILE)
        self.write(f"gone/{ROUTER}", "")
        told = [text for _ in range(8) for text in self.minute(50)]
        self.assertEqual(told, [ROUTER_GONE])
        self.assertEqual(self.store().last()["net"], "router")

    def test_says_it_over_the_way_that_still_works(self):
        self.write("closed/default", "")
        told = [text for _ in range(20) for text in self.minute(50)]
        self.assertEqual(told, [ROUTER_GONE])

    def spoken(self):
        """Returns:
            What he said into the room in eight minutes in which no message gets through.
        """
        self.config["network"]["say"] = ["speak"]
        self.write("closed/default", "")
        self.write("closed/wlan0", "")
        before = len(self.calls("box speak"))
        for _ in range(8):
            self.minute(50)
        return self.calls("box speak")[before:]

    def test_says_it_aloud_when_no_way_works(self):
        self.assertEqual(self.spoken(), [f"box speak {ROUTER_GONE}"])

    def test_an_idle_state_does_not_keep_him_quiet_and_a_broken_one_does(self):
        self.write("run/walle/state.json", "{")
        self.assertEqual(self.spoken(), [])
        self.write("run/walle/state.json", json.dumps({"state": "idle"}))
        self.assertEqual(self.spoken(), [f"box speak {ROUTER_GONE}"])

    def test_keeps_quiet_in_the_room_when_muted_or_with_guests(self):
        for state in ("muted", "guest"):
            self.write("run/walle/state.json", json.dumps({"state": state}))
            self.assertEqual(self.spoken(), [])

    def test_the_mute_file_alone_keeps_him_quiet_in_the_room(self):
        self.write("run/walle/state.json", json.dumps({"state": "idle"}))
        mute = self.root / "run/walle/mute"
        for target in ("nowhere", "calls"):
            mute.symlink_to(self.root / target)
            self.assertEqual(self.spoken(), [])
            mute.unlink()
        self.assertEqual(len(self.spoken()), 1)

    def test_a_short_gap_is_not_told(self):
        self.minute(50)
        self.minute(50)
        (self.root / "gone" / ROUTER).unlink()
        told = [text for _ in range(10) for text in self.minute(50)]
        self.assertEqual(told, [])

    def test_a_router_that_answers_but_carries_nobody(self):
        (self.root / "gone" / ROUTER).unlink()
        self.config["network"]["peers"] = ["192.0.2.7", "192.0.2.8"]
        self.write("gone/192.0.2.7", "")
        self.minute(50)
        self.assertEqual(self.store().last()["net"], "ok")
        self.write("gone/192.0.2.8", "")
        told = [text for _ in range(10) for text in self.minute(50)]
        self.assertEqual(told, [NOBODY_HOME])
        self.assertEqual(self.store().last()["net"], "home")


class SignOfLife(Rig):
    def test_leaves_what_the_second_machine_needs(self):
        self.minute(71)
        self.assertTrue(self.sign())
        sign = json.loads(self.read("signs"))
        self.assertEqual((sign["kind"], sign["step"]), ("alive", "warm"))

    def test_a_second_machine_that_is_gone_is_told_once(self):
        self.write("broken/ssh", "")
        told = []
        for _ in range(6):
            told += [text for _ in range(5) for text in self.minute(50)]
            self.assertFalse(self.sign())
        self.assertEqual(len(told), 1)
        self.assertEqual(self.store().last()["net"], "second machine")

    def test_a_closed_way_out_is_not_blamed_on_the_second_machine(self):
        self.write("broken/ssh", "")
        self.write("closed/default", "")
        for _ in range(4):
            self.minute(50)
            self.sign()
        self.assertEqual(self.store().last()["net"], "outside")

    def test_a_watcher_that_stands_still_is_told_with_the_sign(self):
        self.minute(50)
        self.sign()
        self.assertEqual(self.messages(), [])
        self.pass_time(1200)
        self.sign()
        self.pass_time(300)
        self.sign()
        self.assertEqual(len(self.messages()), 1)


    def test_a_long_wait_for_the_passphrase_is_no_standstill(self):
        self.minute(50)
        self.start_again(SECOND)
        self.pass_time(7200)
        self.sign()
        self.minute(50)
        self.sign()
        self.assertEqual(self.messages(), [])

    def test_a_watcher_that_never_runs_after_a_start_is_told(self):
        self.start_again(SECOND)
        self.pass_time(7200)
        self.sign()
        self.pass_time(1200)
        self.sign()
        self.assertEqual(len(self.messages()), 1)


class Goodbye(Rig):
    def test_a_restart_is_written_down_and_told_to_the_second_machine(self):
        self.minute(50)
        self.write("jobs", "7 reboot.target start waiting\n")
        self.assertEqual(self.finish("goodbye")[0], 0)
        self.assertEqual(self.store().goodbye("a" * 32)["kind"], "restart")
        self.assertEqual(json.loads(self.read("signs"))["kind"], "restart")

    def test_a_service_that_only_stops_is_no_goodbye(self):
        self.minute(50)
        self.assertEqual(self.finish("goodbye")[0], 0)
        self.assertIsNone(self.store().goodbye("a" * 32))
        self.assertEqual(self.read("signs"), "")

    def test_a_shutdown_because_of_heat_keeps_its_cause(self):
        self.assertEqual(self.get_too_hot(), 0)
        self.assertEqual(self.store().goodbye("a" * 32)["cause"], "heat")
        self.assertEqual(json.loads(self.read("signs"))["told"], "yes")

    def test_a_farewell_the_owner_never_got_is_no_farewell(self):
        self.write("closed/default", "")
        self.assertEqual(self.get_too_hot(), 0)
        self.assertEqual(json.loads(self.read("signs"))["told"], "no")


class Release(Rig):
    def test_wakes_everything_he_paused(self):
        self.minute(79)
        self.assertEqual(self.finish("release")[0], 0)
        self.assertEqual(self.container("ollama"), "running")

    def test_takes_back_that_he_is_hot(self):
        self.minute(71)
        self.assertEqual(self.shown()["state"], "hot")
        self.assertEqual(self.finish("release")[0], 0)
        self.assertEqual(self.shown()["state"], "idle")

    def test_wakes_even_with_broken_settings(self):
        self.minute(79)
        with self.start_program("release") as program:
            self.write("etc/pi.toml", "act = True")
            program.communicate(timeout=60)
        self.assertEqual(program.returncode, 0)
        self.assertEqual(self.container("ollama"), "running")

    def test_says_no_when_something_stays_paused(self):
        self.minute(79)
        self.write("broken/docker", "")
        self.assertNotEqual(self.finish("release")[0], 0)
