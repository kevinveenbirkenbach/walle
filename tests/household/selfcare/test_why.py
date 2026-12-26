import json
import time

from walle_selfcare import why
from walle_selfcare.pi import sensors
from walle_selfcare.store import Store

from ._machine import FIRST, ROUTER, SECOND
from ._rig import Rig

HOURS = 3600
CHOSEN = "proc/device-tree/chosen"
HOT_ALARM = "thermal thermal_zone0: cpu-thermal: critical temperature reached"


def line(at, transport, text):
    """Args:
        at: Unix time.
        transport: kernel or syslog, as the journal keeps it.
        text: the message.

    Returns:
        One line of journalctl -o json.
    """
    stamp = str(at * 1_000_000)
    return json.dumps(
        {"__REALTIME_TIMESTAMP": stamp, "_TRANSPORT": transport, "MESSAGE": text}
    )


class Why(Rig):
    def setUp(self):
        super().setUp()
        self.write(f"journal/{FIRST}", "")

    def live(self, minutes):
        """Args:
            minutes: how long he runs well.
        """
        for _ in range(minutes):
            self.minute(50)

    def note_log(self, *said):
        """Args:
            said: (transport, text) pairs that end the system log of the first start.
        """
        lines = [line(self.now, transport, text) for transport, text in said]
        self.write(f"journal/{FIRST}", "\n".join(lines))

    def report(self, name, number):
        """Args:
            name: property of the device tree.
            number: what the chip reports about the last reset.
        """
        path = self.root / CHOSEN / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(number.to_bytes(4, "big"))

    def explain(self):
        """Returns:
            The cause and the sentences.
        """
        self.place()
        boot, up = sensors.boot(self.root)
        store = Store(self.root / "var" / "values.db")
        try:
            rsts, power_reset = sensors.resets(self.root)
            here = {"at": self.now, "boot": boot, "up": up}
            here |= {"rsts": rsts, "power_reset": power_reset}
            return why.explain(store, self.config["why"]["silent_minutes"], here)
        finally:
            store.close()

    def come_back(self):
        """Returns:
            The cause after three silent hours and a new start.
        """
        self.pass_time(3 * HOURS)
        self.start_again(SECOND)
        self.live(2)
        cause, sentences = self.explain()
        self.assertEqual(len(sentences), 5)
        return cause


class Causes(Why):
    def test_heat_that_switched_him_off(self):
        for _ in range(3):
            self.minute(85)
        self.note_log(("syslog", "Reached target poweroff.target - System Power Off."))
        self.assertEqual(self.come_back(), why.HEAT)

    def test_heat_that_the_chip_ended(self):
        self.live(3)
        self.note_log(("kernel", HOT_ALARM))
        self.assertEqual(self.come_back(), why.HEAT)

    def test_heat_and_a_guard_from_the_power_chip(self):
        for mask, cause in ((0x4, why.HEAT), (0x10, why.CRASH)):
            with self.subTest(cause):
                self.setUp()
                self.live(3)
                self.note_log(("syslog", "Started something."))
                self.report("power/power_reset", mask)
                self.assertEqual(self.come_back(), cause)

    def test_voltage_from_the_last_values(self):
        self.live(2)
        self.write("throttled", "0x50005\n")
        self.live(1)
        self.note_log(("syslog", "Started something."))
        self.assertEqual(self.come_back(), why.VOLTAGE)

    def test_voltage_from_the_log(self):
        self.live(3)
        self.note_log(("kernel", "hwmon hwmon2: Undervoltage detected!"))
        self.assertEqual(self.come_back(), why.VOLTAGE)

    def test_voltage_that_came_back_is_no_reason(self):
        self.live(3)
        self.note_log(
            ("kernel", "hwmon hwmon2: Undervoltage detected!"),
            ("kernel", "hwmon hwmon2: Voltage normalised"),
        )
        self.assertEqual(self.come_back(), why.UNKNOWN)

    def test_voltage_from_the_power_chip(self):
        self.live(3)
        self.report("power/power_reset", 0x2)
        self.assertEqual(self.come_back(), why.VOLTAGE)

    def test_power_cut(self):
        self.live(3)
        self.note_log(("syslog", "Started something."))
        self.report("bootloader/rsts", 0x1000)
        self.assertEqual(self.come_back(), why.POWER)

    def test_crash(self):
        self.live(3)
        self.note_log(("kernel", "Kernel panic - not syncing: Fatal exception"))
        self.report("bootloader/rsts", 0x1000)
        self.assertEqual(self.come_back(), why.CRASH)

    def test_a_planned_restart_from_his_goodbye(self):
        self.live(3)
        store = self.store()
        store.add_goodbye(FIRST, self.now, "restart", "planned")
        self.assertEqual(self.come_back(), why.PLANNED)

    def test_a_planned_restart_from_the_log(self):
        self.live(3)
        self.note_log(("syslog", "The system will reboot now!"))
        self.assertEqual(self.come_back(), why.PLANNED)

    def test_never_off(self):
        self.live(3)
        self.write(f"gone/{ROUTER}", "")
        self.live(30)
        (self.root / "gone" / ROUTER).unlink()
        self.live(3)
        self.assertEqual(self.explain()[0], why.NETWORK)

    def test_an_outage_right_after_a_network_gap_is_no_network_gap(self):
        self.live(3)
        self.write(f"gone/{ROUTER}", "")
        self.live(15)
        (self.root / "gone" / ROUTER).unlink()
        self.live(6)
        self.note_log(("kernel", "Kernel panic - not syncing: Fatal exception"))
        self.assertEqual(self.come_back(), why.CRASH)

    def test_a_router_that_needs_longer_after_a_power_cut_is_not_the_cause(self):
        self.live(3)
        self.note_log(("syslog", "Started something."))
        self.report("bootloader/rsts", 0x1000)
        self.write(f"gone/{ROUTER}", "")
        self.assertEqual(self.come_back(), why.POWER)
        self.live(15)
        (self.root / "gone" / ROUTER).unlink()
        self.live(3)
        self.assertEqual(self.explain()[0], why.POWER)

    def test_a_network_that_comes_and_goes_is_one_silence(self):
        self.live(3)
        for _ in range(2):
            self.write(f"gone/{ROUTER}", "")
            self.live(12)
            (self.root / "gone" / ROUTER).unlink()
            self.live(4)
        cause, sentences = self.explain()
        self.assertEqual(cause, why.NETWORK)
        self.assertRegex(sentences[0], r"\b2[67] minutes")

    def test_the_proof_of_the_chip_counts_before_the_first_run(self):
        self.live(3)
        self.note_log(("syslog", "Started something."))
        self.report("bootloader/rsts", 0x1000)
        self.pass_time(3 * HOURS)
        self.start_again(SECOND)
        self.assertEqual(self.explain()[0], why.POWER)


class NoGuess(Why):
    def test_a_log_that_says_nothing(self):
        self.live(3)
        self.assertEqual(self.come_back(), why.UNKNOWN)

    def test_a_log_that_breaks_off(self):
        self.live(3)
        self.note_log(("syslog", "Started something."))
        self.assertEqual(self.come_back(), why.UNKNOWN)

    def test_an_old_sign_in_the_log_is_no_reason(self):
        self.live(3)
        old = line(self.now - HOURS, "kernel", "hwmon hwmon2: Undervoltage detected!")
        new = line(self.now, "syslog", "Started something.")
        self.write(f"journal/{FIRST}", f"{old}\n{new}")
        self.assertEqual(self.come_back(), why.UNKNOWN)

    def test_a_log_that_ended_long_before_the_silence_is_no_reason(self):
        for transport, text in (
            ("kernel", "hwmon hwmon2: Undervoltage detected!"),
            ("kernel", "Kernel panic - not syncing: Fatal exception"),
            ("kernel", HOT_ALARM),
            ("syslog", "The system will reboot now!"),
        ):
            with self.subTest(text):
                self.setUp()
                self.live(3)
                old = line(self.now - 2 * HOURS, transport, text)
                self.write(f"journal/{FIRST}", old)
                self.assertEqual(self.come_back(), why.UNKNOWN)

    def test_a_log_that_goes_on_after_the_last_values_counts(self):
        self.live(3)
        self.pass_time(HOURS)
        self.note_log(("kernel", "Kernel panic - not syncing: Fatal exception"))
        self.assertEqual(self.come_back(), why.CRASH)

    def test_names_a_program_chose_are_no_proof(self):
        for text in (
            "Memory cgroup out of memory: Killed process 7 (Kernel panic - ) total-vm:9kB",
            f"oom-kill:constraint=CONSTRAINT_MEMCG,task_memcg=/{HOT_ALARM},task=x,pid=7",
            "Internal error:[7]: segfault at 0 ip 0 sp 0 error 4",
            "[      7]     0     7     9     9    9    0    0 hwmon hwmon1: U",
        ):
            with self.subTest(text):
                self.setUp()
                self.live(3)
                self.note_log(("kernel", text))
                self.assertEqual(self.come_back(), why.UNKNOWN)

    def test_a_crash_claimed_by_a_program_is_no_crash(self):
        self.live(3)
        self.note_log(("syslog", "Kernel panic - not syncing: made up"))
        self.assertEqual(self.come_back(), why.UNKNOWN)

    def test_a_watcher_that_stood_still(self):
        self.live(3)
        self.pass_time(3 * HOURS)
        self.live(3)
        self.assertEqual(self.explain()[0], why.UNKNOWN)

    def test_no_silence(self):
        self.live(15)
        cause, sentences = self.explain()
        self.assertIsNone(cause)
        self.assertEqual(len(sentences), 1)


class Clock(Why):
    def test_a_clock_that_starts_with_an_old_time(self):
        self.live(3)
        self.note_log(("kernel", "Kernel panic - not syncing: Fatal exception"))
        fell = self.now
        self.start_again(SECOND)
        self.live(2)
        self.now = fell + 5 * HOURS
        self.live(20)
        cause, sentences = self.explain()
        self.assertEqual(cause, why.CRASH)
        self.assertRegex(sentences[0], r"\b(29\d|300) minutes")


class Program(Why):
    def test_prints_five_lines(self):
        self.now = int(time.time()) - 4 * HOURS
        self.live(3)
        self.pass_time(3 * HOURS)
        self.start_again(SECOND)
        self.live(2)
        self.up += HOURS
        status, said, _ = self.finish("why")
        self.assertEqual(status, 0)
        self.assertEqual(len(said.splitlines()), 5)
