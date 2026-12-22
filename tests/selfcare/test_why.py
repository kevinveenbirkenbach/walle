import json
import time

from walle_selfcare import why
from walle_selfcare.pi import sensors
from walle_selfcare.store import Store

from .rig import FIRST, ROUTER, SECOND, Rig

HOURS = 3600
CHOSEN = "proc/device-tree/chosen"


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
        self.note_log(("kernel", "thermal: critical temperature reached (110 C)"))
        self.assertEqual(self.come_back(), why.HEAT)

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

    def test_planned_restart_with_and_without_his_goodbye(self):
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

    def test_a_plug_pulled_to_cure_the_network(self):
        self.live(3)
        self.write(f"gone/{ROUTER}", "")
        self.live(30)
        (self.root / "gone" / ROUTER).unlink()
        self.assertEqual(self.come_back(), why.NETWORK)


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
