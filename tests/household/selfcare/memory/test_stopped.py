import os
import subprocess
import time
from contextlib import redirect_stdout
from io import StringIO

from walle_selfcare.memory import tasks

from .._rig import Rig

DAY = 86400
HOUR = 3600
GROUP = "sys/fs/cgroup/system.slice/walle-sign.service"
MIB = 1 << 20


class Stopped(Rig):
    def setUp(self):
        super().setUp()
        with redirect_stdout(StringIO()):
            tasks.TASKS["limits-on"](self.place(), self.store())
        self.write("proc/self/cgroup", "0::/system.slice/walle-sign.service\n")
        self.write("began", "0\n")

    def end(self, up, peak, files):
        """Args:
            up: seconds since the start of the Pi; the program runs since then.
            peak: MiB it took at most, with the copies of files.
            files: MiB of these copies.

        Returns:
            What is kept about it.
        """
        self.write("proc/uptime", f"{up}.00 1.00\n")
        self.write(f"{GROUP}/memory.peak", f"{peak * MIB}\n")
        self.write(f"{GROUP}/memory.stat", f"anon 5\nactive_file {files * MIB}\ninactive_file 0\n")
        self.stop("success", "walle-sign")
        kept = (self.root / "run/walle-memory/most").glob("walle-sign")
        return [word for file in kept for word in file.read_text(encoding="ascii").split()]

    def stop(self, result, program):
        """Args:
            result: why systemd says the program ended.
            program: its name.
        """
        command = ["bash", str(self.root / tasks.LIB / "stopped.sh"), program, f"{program}.service"]
        subprocess.run(command, env=os.environ | {"SERVICE_RESULT": result}, check=True, timeout=30)

    def test_the_first_message_says_when_the_program_comes_back(self):
        self.up = 90000
        now, turn, start = "starts again now", "comes back with its next turn", "comes back when my computer starts again"
        for restart, forced, trigger, when in (
            ("no", "SIGKILL", "walle-sign.timer", now), ("always", "", "", now), ("no", "", "walle-sign.timer", turn), ("no", "", "", start),
        ):
            with self.subTest(restart=restart, forced=forced, trigger=trigger):
                self.write("TriggeredBy", f"{trigger}\n")
                self.write("Restart", f"{restart}\n")
                self.write("RestartForceExitStatus", f"{forced}\n")
                self.place()
                self.stop("oom-kill", "walle-sign")
                (told,) = self.minute(50)
                self.assertEqual([each for each in (now, turn, start) if each in told], [when], told)
                self.pass_time(2 * HOUR)

    def stopped_at(self, program, *times):
        """Args:
            program: its name.
            times: seconds since the start of the Pi; at each one it is ended for its memory.

        Returns:
            The number of each stop that is written down.
        """
        for up in times:
            self.write("proc/uptime", f"{up}.00 1.00\n")
            self.stop("oom-kill", program)
        lines = self.read("run/walle-memory/stops").splitlines()
        return [int(line.split()[1]) for line in lines if line.split()[2] == program]

    def test_a_guard_is_never_kept_off_and_fills_no_file(self):
        shut = self.root / "run/walle-memory/shut"
        self.assertEqual(self.stopped_at("walle-sign", 90, 91, 92), [1, 2, 3])
        self.assertTrue((shut / "walle-sign.service").exists())
        asked = len(self.calls("systemctl --no-block stop"))
        self.assertEqual(self.stopped_at("walle-watch", *range(100, 110)), [1, 2, 3])
        self.assertFalse((shut / "walle-watch.service").exists())
        self.assertEqual(len(self.calls("systemctl --no-block stop")), asked)
        self.assertEqual(self.stopped_at("walle-watch", 100 + 2 * HOUR), [1, 2, 3, 1])

    def test_a_short_run_leaves_the_most_it_took_without_files(self):
        self.assertEqual(self.end(600, 90, 10), [])
        today = str(int(time.time()) // DAY)
        self.assertEqual(self.end(30, 90, 10), ["walle-sign", today, "80"])
        self.assertEqual(self.end(30, 50, 0), ["walle-sign", today, "80"])
        self.assertEqual(self.end(30, 95, 0), ["walle-sign", today, "95"])

    def test_a_run_whose_start_nobody_knows_is_no_short_one(self):
        self.write("began", "\n")
        self.assertEqual(self.end(30, 90, 10), [])

    def test_a_new_day_begins_anew(self):
        self.write("run/walle-memory/most/walle-sign", "walle-sign 20000 99\n")
        self.assertEqual(self.end(30, 50, 0)[2], "50")
