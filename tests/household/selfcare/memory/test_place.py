import os
import shutil
import subprocess
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from walle_selfcare.config import ConfigError
from walle_selfcare.memory import option, table, tasks
from walle_selfcare.shell import CommandError

from .. import ROOT
from .._rig import Rig

UNITS = "etc/systemd/system"
OURS = "90-walle-memory.conf"
BOX = "box"
ANALYZE = "systemd-analyze"


class Place(Rig):
    def do(self, task):
        """Args:
            task: name of a task of the memory limits.

        Returns:
            What the owner reads.
        """
        said = StringIO()
        with redirect_stdout(said):
            tasks.TASKS[task](self.place(), self.store())
        return said.getvalue()

    def limits(self, system):
        """Args:
            system: folder of the Pi or of a box below the stand-in machine.

        Returns:
            Settings of each unit that has a limit, by the name of the unit.
        """
        files = sorted((self.root / system / UNITS).glob(f"*.d/{OURS}"))
        return {file.parent.name[:-2]: file.read_text("utf-8").splitlines() for file in files}

    def expected(self, place):
        """Args:
            place: pi, box or home.

        Returns:
            Limit in MiB by the name of the unit, as the table says.
        """
        rows = [row for row in table.rows() if row.place == place and row.kind in (table.GROUP, table.SERVICE)]
        names = {row: row.program if row.kind == table.GROUP else f"{row.program}.service" for row in rows}
        return {name: row.limit_mib for row, name in names.items()}

    def check(self, system, place):
        """Args:
            system: folder of the Pi or of a box below the stand-in machine.
            place: whose limits must be there.
        """
        found = self.limits(system)
        self.assertEqual(found.keys(), self.expected(place).keys())
        for name, mib in self.expected(place).items():
            self.assertIn(f"MemoryMax={mib}M", found[name], name)

    def test_each_place_gets_its_own_limits(self):
        self.do("limits-on")
        self.check("", "pi")
        self.check(BOX, "box")

    def test_only_the_important_ones_stay_out_of_the_group(self):
        self.do("limits-on")
        inside = {name for name, lines in self.limits(BOX).items() if "Slice=walle.slice" in lines}
        rows = [row for row in table.rows() if row.place == "box" and row.importance == "group"]
        self.assertEqual(inside, {f"{row.program}.service" for row in rows if row.kind == table.SERVICE})

    def test_an_older_systemd_gets_no_line_it_refuses(self):
        for release, there in (("252 (252.39-1~deb12u1)", False), ("255 (255.4)", False), ("257 (257.9-1~deb13u1)", True)):
            with self.subTest(release):
                self.write("systemd", f"systemd {release}\n")
                self.do("limits-on")
                self.assertEqual("RestartForceExitStatus=SIGKILL" in self.limits("")["walle-watch.service"], there)

    def test_a_systemd_that_does_not_say_its_release_gets_nothing(self):
        self.write("systemd", "\n")
        with self.assertRaises(CommandError):
            self.do("limits-on")
        self.assertEqual(self.limits(""), {})

    def test_a_second_run_changes_nothing(self):
        self.do("limits-on")
        before = self.limits(""), self.limits(BOX)
        self.do("limits-on")
        self.assertEqual((self.limits(""), self.limits(BOX)), before)

    def test_a_second_run_repairs_a_first_one_that_broke_off(self):
        self.write("broken/systemctl", "")
        with self.assertRaises(CommandError):
            self.do("limits-on")
        (self.root / "broken/systemctl").unlink()
        done = len(self.calls("systemctl daemon-reload"))
        self.do("limits-on")
        self.assertGreater(len(self.calls("systemctl daemon-reload")), done)

    def test_new_limits_let_a_program_start_again_that_stayed_off(self):
        self.write("run/walle-memory/shut/walle-watch.service", "walle-watch\n")
        self.write("run/walle-memory/off/walle-watch", "walle-watch.timer\n")
        self.do("limits-on")
        self.assertFalse((self.root / "run/walle-memory/shut").exists())
        self.assertTrue((self.root / "run/walle-memory/off/walle-watch").exists())

    def test_a_program_that_left_the_table_loses_its_limit_and_nothing_else(self):
        self.write(f"{UNITS}/walle-old.service.d/{OURS}", "[Service]\nMemoryMax=1M\n")
        self.write(f"{UNITS}/walle-watch.service.d/mine.conf", "[Service]\nNice=5\n")
        self.do("limits-on")
        self.assertFalse((self.root / UNITS / "walle-old.service.d").exists())
        self.do("limits-off")
        self.assertEqual((self.limits(""), self.limits(BOX)), ({}, {}))
        self.assertEqual(self.read(f"{UNITS}/walle-watch.service.d/mine.conf"), "[Service]\nNice=5\n")

    def test_a_unit_with_a_limit_of_its_own_loses_that_one_too(self):
        old = "[Service]\nMemoryMax=1200M\nMemorySwapMax=0\n"
        for name in (f"{UNITS}/walle-watch.service", f"{BOX}/{UNITS}/walle-voice.service"):
            self.write(name, old)
        self.write("backup", "walle-watch.service loaded active running\n")
        for _ in range(2):
            self.do("limits-on")
            self.check("", "pi")
            self.check(BOX, "box")
            self.do("limits-off")
            free = ["[Service]", "MemoryMax=infinity", "MemorySwapMax=infinity"]
            self.assertEqual(self.limits(""), {"walle-watch.service": free})
            self.assertEqual(self.limits(BOX), {"walle-voice.service": free})
            asked = [call for call in self.calls("systemctl set-property") if " walle-watch.service " in call]
            self.assertTrue(asked[-1].endswith("MemoryMax=infinity MemorySwapMax=infinity"), asked[-1])

    def test_a_unit_that_only_keeps_out_of_the_swap_keeps_that_wish(self):
        self.write(f"{BOX}/{UNITS}/walle-voice.service", "[Service]\nMemorySwapMax=0\n")
        self.do("limits-on")
        self.do("limits-off")
        self.assertEqual(self.limits(BOX), {})

    def test_a_box_that_does_not_answer_is_named_and_the_pi_is_ready_all_the_same(self):
        self.write("broken/incus", "")
        said = self.do("limits-on")
        self.assertIn("The programs in the box walle did not get the change", said)
        self.check("", "pi")
        self.assertTrue(option.asks(self.read(option.FILE)))

    def test_a_box_that_does_not_run_is_named(self):
        (self.root / "sys/fs/cgroup/lxc.payload.walle").rename(self.root / "gone/box")
        self.assertIn("The box walle lives in does not run", self.do("limits-on"))
        self.assertEqual(self.calls("incus"), [])

    def test_the_box_of_the_smart_home_gets_its_limits_too(self):
        self.write("sys/fs/cgroup/lxc.payload.home-nest_nest/memory.max", "max\n")
        self.do("limits-on")
        self.assertIn("incus exec nest --project home-nest -- bash /usr/local/lib/walle-memory/place.sh home", self.calls("incus"))

    def test_starts_only_programs_of_the_table_in_the_place_they_belong_to(self):
        place = self.place()
        for asked, begin, program in (
            ("walle-watch", "bash", "walle-watch"),
            ("walle-voice.", "incus", "walle-voice"),
            ("walle-backup", "bash", "walle-backup@"),
        ):
            with self.subTest(asked):
                place.program = asked
                with patch.object(tasks, "run", return_value="OK\n") as run, redirect_stdout(StringIO()):
                    tasks.start(place, None)
                self.assertEqual((run.call_args.args[0][0], run.call_args.args[0][-1]), (begin, program))
        place.program = "sshd"
        with self.assertRaises(ConfigError):
            tasks.start(place, None)

    def complaints(self, folder, names):
        """Args:
            folder: holds units and their limits.
            names: units that systemd reads.

        Returns:
            What it says about each of them.
        """
        words = [ANALYZE, "verify", "--man=no", "--recursive-errors=no", *(str(folder / name) for name in names)]
        done = subprocess.run(words, env=os.environ | {"SYSTEMD_UNIT_PATH": f"{folder}:"}, capture_output=True, text=True, check=False)
        return set(done.stderr.splitlines())

    @unittest.skipIf(shutil.which(ANALYZE) is None, "needs systemd-analyze")
    def test_systemd_takes_each_unit_with_its_limit_as_well_as_without(self):
        release = subprocess.run([ANALYZE, "--version"], capture_output=True, text=True, check=True).stdout
        self.write("systemd", release)
        folders = {"pi": self.root / UNITS, "box": self.root / BOX / UNITS}
        names = {place: [] for place in folders}
        for row in table.rows():
            if row.unit.endswith(".service") and row.place in folders:
                names[row.place].append(f"{row.program}.service")
                folders[row.place].mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / row.unit, folders[row.place] / names[row.place][-1])
        before = {place: self.complaints(folder, names[place]) for place, folder in folders.items()}
        self.do("limits-on")
        for place, folder in folders.items():
            self.assertEqual(self.complaints(folder, names[place]) - before[place], set(), place)
