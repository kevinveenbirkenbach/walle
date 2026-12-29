from contextlib import redirect_stdout
from io import StringIO

from walle_selfcare.memory import option, table, tasks

from .._rig import Rig

GROUPS = "sys/fs/cgroup"
WATCH = f"{GROUPS}/system.slice/walle-watch.service"
GB_8 = "MemTotal: 8240000 kB\nMemAvailable: 8000000 kB\n"
WATCHER = table.limit(table.SERVICE, "walle-watch", "pi")
LIFE_SIGN = table.limit(table.SERVICE, "walle-sign", "pi")
HIS_BOX = table.limit(table.BOX, table.WALLE, "pi")
ALL = sum(row.limit_mib for row in table.important()) + table.limit(table.GROUP, "walle.slice", "pi")


class Show(Rig):
    def takes(self, mib):
        """Args:
            mib: what the watcher takes from now on.
        """
        self.write(f"{WATCH}/memory.current", f"{mib << 20}\n")
        self.write(f"{WATCH}/memory.stat", "active_file 0\ninactive_file 0\n")
        self.write(f"{WATCH}/memory.max", f"{WATCHER << 20}\n")

    def shown(self):
        """Returns:
            The lines of make memory.
        """
        said = StringIO()
        with redirect_stdout(said):
            tasks.TASKS["memory"](self.place(), self.store())
        return said.getvalue().splitlines()

    def test_one_line_per_program_with_now_most_and_limit(self):
        self.write("proc/meminfo", GB_8)
        self.takes(90)
        self.minute(50)
        self.takes(40)
        head, *lines, sums, last = self.shown()
        self.assertEqual(head.split(), ["program", "takes", "now", "took", "at", "most", "may", "take"])
        self.assertEqual(len(lines), len([row for row in table.rows() if row.kind != table.SYSTEM]))
        (watch,) = [line for line in lines if "walle-watch" in line]
        self.assertEqual(watch.split()[-6:], ["40", "MiB", "90", "MiB", str(WATCHER), "MiB"])
        (sign,) = [line for line in lines if "walle-sign" in line]
        self.assertEqual(sign.split()[-6:], ["not", "running", "not", "known", str(LIFE_SIGN), "MiB"])
        self.assertIn("has 8046 MiB", sums)
        self.assertNotIn("more than the Pi has", sums)
        self.assertEqual(last, option.WORKS)

    def test_counts_the_limit_that_runs_before_the_one_of_the_table(self):
        self.write("proc/meminfo", GB_8)
        box = f"{GROUPS}/lxc.payload.walle"
        self.write(f"{box}/memory.current", "1\n")
        self.write(f"{box}/memory.stat", "active_file 0\ninactive_file 0\n")
        self.write(f"{box}/memory.max", f"{8192 << 20}\n")
        self.assertIn(f"{ALL - HIS_BOX + 8192 - (8240000 >> 10)} MiB more than the Pi has", self.shown()[-2])

    def test_a_box_with_less_than_the_table_is_named_when_the_owner_asks(self):
        box = f"{GROUPS}/lxc.payload.walle"
        self.write(f"{box}/memory.current", "1\n")
        self.write(f"{box}/memory.stat", "active_file 0\ninactive_file 0\n")
        for mib, lines in ((HIS_BOX - 1, 2), (HIS_BOX, 1)):
            with self.subTest(mib):
                self.write(f"{box}/memory.max", f"{mib << 20}\n")
                said = StringIO()
                with redirect_stdout(said):
                    tasks.TASKS["limits"](self.place(), self.store())
                works, *more = said.getvalue().splitlines()
                self.assertEqual((works, len(more) + 1), (option.WORKS, lines))
                self.assertTrue(all(f"{mib} MiB, and the table says {HIS_BOX} MiB" in line for line in more), more)

    def test_a_kernel_without_limits_does_not_make_programs_look_stopped(self):
        self.write("proc/meminfo", GB_8)
        self.write(f"{WATCH}/cgroup.procs", "1\n")
        (watch,) = [line for line in self.shown() if "walle-watch" in line]
        self.assertEqual(watch.split()[1:5], ["not", "known", "not", "known"])

    def test_says_when_the_limits_do_not_fit_into_this_pi(self):
        self.write("proc/meminfo", GB_8.replace("8240000", "4096000"))
        self.assertIn(f"{ALL - (4096000 >> 10)} MiB more than the Pi has", self.shown()[-2])
