import json
import shutil
import subprocess
import time
import unittest
import uuid
from pathlib import Path

from walle_selfcare.memory import table

from .. import ROOT

HERE = Path(__file__).resolve().parent
GROUPS = "/sys/fs/cgroup"
LIB = "/usr/local/lib/walle-memory"
STOPS = "/run/walle-memory/stops"
UNITS = "/etc/systemd/system"
PATIENCE = 120
SMALL = (
    ("group", "walle.slice", "group", 120, "part"),
    ("service", "important", "always", 100, "all"),
    ("service", "greedy", "always", 60, "all"),
    ("service", "minute", "always", 60, "all"),
    ("service", "many@", "always", 60, "all"),
    ("service", "calm", "group", 60, "all"),
    ("service", "grows", "group", 110, "all"),
    ("service", "guard", "always", 60, "all"),
)
GUARD = (table.NOTHING, table.YES)
WATCH = (
    *("python3", "-m", "walle_selfcare", "limits-on", "--root", "/", "--instance", "walle"),
    *("--project", "default", "--etc", "/etc/walle-selfcare", "--var", "/var/lib/walle-selfcare"),
)


def docker(*words):
    """Args:
        words: arguments of docker.

    Returns:
        The finished process.
    """
    return subprocess.run(["docker", *words], capture_output=True, text=True, timeout=600, check=False)


def can_limit():
    """Returns:
        Whether Docker runs here with a kernel that limits memory by control groups of version 2.
    """
    if shutil.which("docker") is None:
        return False
    said = docker("info", "--format", "{{.CgroupVersion}} {{.MemoryLimit}}").stdout
    return said.split() == ["2", "true"]


@unittest.skipUnless(can_limit(), "needs Docker and a kernel with control groups of version 2")
class Kernel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        built = docker("build", "--quiet", str(HERE / "machine"))
        if built.returncode:
            raise RuntimeError(built.stderr)
        cls.image = built.stdout.strip()

    def setUp(self):
        self.name = f"walle-memory-{uuid.uuid4().hex[:8]}"
        self.addCleanup(docker, "rm", "--force", "--volumes", self.name)
        begun = docker(
            *("run", "--detach", "--privileged", "--cgroupns", "private", "--network", "none"),
            *("--name", self.name, "--tmpfs", "/run", "--volume", f"{ROOT}:/walle:ro"),
            *("--env", "PYTHONDONTWRITEBYTECODE=1", "--env", "PYTHONPATH=/walle/scripts/household/selfcare"),
            self.image,
        )
        self.assertEqual(begun.returncode, 0, begun.stderr)
        self.wait(lambda: self.inside("systemctl", "is-active", "basic.target").returncode == 0)
        self.write("/boot/firmware/cmdline.txt", "root=/dev/sda2 rootwait\n")
        self.do("mkdir", "-p", "/var/lib/walle-selfcare")
        self.do(*WATCH)

    def inside(self, *words):
        """Args:
            words: a command for the machine.

        Returns:
            The finished process.
        """
        return docker("exec", self.name, *words)

    def do(self, *words):
        """Args:
            words: a command for the machine that has to succeed.

        Returns:
            What it wrote.
        """
        done = self.inside(*words)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def write(self, path, text):
        """Args:
            path: file of the machine.
            text: its new content.
        """
        words = ["docker", "exec", "--interactive", self.name, "install", "-D", "-m", "0644", "/dev/stdin", path]
        subprocess.run(words, input=text, text=True, check=True, timeout=60)

    def wait(self, holds):
        """Args:
            holds: tells whether the thing we wait for is there.
        """
        end = time.monotonic() + PATIENCE
        while not holds():
            self.assertLess(time.monotonic(), end, "waited too long")
            time.sleep(0.5)

    def eater(self, program, most, pause, more):
        """Args:
            program: name of a service.
            most: MiB it wants to hold.
            pause: seconds between two bites of 4 MiB.
            more: further lines of its section.
        """
        begin = f"[Service]\nExecStart=/usr/bin/python3 /_eat.py {most} {pause}\n{more}"
        self.write(f"{UNITS}/{program}.service", begin)

    def small_table(self):
        head = "\t".join(table.Row._fields)
        rows = [(kind, name, "pi", role, str(mib), "first", ends, "-", "-", GUARD[name == "guard"]) for kind, name, role, mib, ends in SMALL]
        self.write(f"{LIB}/table.tsv", "\n".join([head, *("\t".join(row) for row in rows)]) + "\n")
        self.do("bash", f"{LIB}/place.sh", "pi")
        self.do("systemctl", "daemon-reload")

    def stops(self):
        """Returns:
            Program and number of each stop, in their order.
        """
        lines = [line.split() for line in self.inside("cat", STOPS).stdout.splitlines()]
        return [(program, int(count)) for _, count, program, *_ in lines]

    def holds(self, folder, mib):
        """Args:
            folder: group of the kernel.
            mib: memory.

        Returns:
            Whether it takes at least that much now.
        """
        now = self.inside("cat", f"{GROUPS}/{folder}/memory.current").stdout
        return now.strip().isdigit() and int(now) >= mib << 20

    def runs(self, *programs):
        """Args:
            programs: names of services.

        Returns:
            The number of the running process of each; it changes when one starts again.
        """
        asked = [f"{program}.service" for program in programs]
        return self.do("systemctl", "show", "--value", "--property=MainPID", *asked).split()

    def serve(self, rows):
        """Args:
            rows: lines of the table. Each program gets a calm process of its name.
        """
        for row in rows:
            if row.program.endswith("-"):
                self.do("systemd-run", f"--unit={row.program}7", "sleep", "infinity")
                continue
            self.write(f"{UNITS}/{row.program}.service", "[Service]\nExecStart=/bin/sleep infinity\n")
            self.do("systemctl", "daemon-reload")
            self.do("systemctl", "start", f"{row.program}one" if row.program.endswith("@") else row.program)

    def test_each_program_runs_with_exactly_the_limit_of_the_table(self):
        for place in ("pi", *table.INSIDE):
            with self.subTest(place):
                rows = [row for row in table.rows() if row.place == place and row.kind == table.SERVICE]
                self.do("bash", f"{LIB}/place.sh", place)
                self.serve(rows)
                asked = {row.program: [row.limit_mib] for row in table.rows() if row.place == place}
                known = json.loads(self.do("python3", "/_limits.py", place))
                self.assertEqual(known, {name: asked[name] for name in known})
                self.assertGreater(len(known), len(rows))

    def test_a_new_number_and_the_end_of_all_limits_reach_a_program_that_runs(self):
        self.small_table()
        self.eater("calm", 20, 0, "")
        self.do("systemctl", "daemon-reload")
        self.do("systemctl", "start", "calm")
        limit = f"{GROUPS}/walle.slice/calm.service/memory.max"
        self.assertEqual(self.do("cat", limit).strip(), str(60 << 20))
        before = self.runs("calm")
        self.do("sed", "-i", "s/\\t60\\t/\\t50\\t/", f"{LIB}/table.tsv")
        self.do("bash", f"{LIB}/place.sh", "pi")
        self.assertEqual(self.do("cat", limit).strip(), str(50 << 20))
        self.do("bash", f"{LIB}/place.sh", "none")
        self.assertEqual(self.do("cat", limit).strip(), "max")
        self.do("systemctl", "daemon-reload")
        self.assertEqual(self.do("cat", limit).strip(), "max")
        self.assertEqual(self.runs("calm"), before)

    def test_one_that_eats_comes_back_twice_and_then_stays_off(self):
        self.small_table()
        self.eater("important", 40, 0, "")
        self.eater("greedy", 4000, 0, "Restart=always\n")
        self.eater("minute", 4000, 0, "Type=oneshot\n")
        self.eater("many@", "%i", 0, "")
        self.write(f"{UNITS}/minute.timer", "[Timer]\nOnActiveSec=1\nOnUnitActiveSec=5\nAccuracySec=1s\n")
        needs = "[Unit]\nRequires=greedy.service\nAfter=greedy.service\n[Service]\n"
        needs += "ExecStartPre=/bin/sleep 20\nExecStart=/bin/sleep infinity\n"
        self.write(f"{UNITS}/needs.service", needs)
        self.do("systemctl", "daemon-reload")
        self.do("systemctl", "start", "important")
        self.wait(lambda: self.holds("system.slice/important.service", 40))
        before = self.runs("important")
        self.do("systemctl", "start", "--no-block", "needs", "minute.timer", "many@4000")
        self.wait(lambda: len(self.stops()) >= 9)
        time.sleep(10)
        for program in ("greedy", "minute", "many@"):
            self.assertEqual([count for name, count in self.stops() if name == program], [1, 2, 3])
        self.assertNotRegex(self.do("cat", STOPS), "(greedy|minute) (later|restart)")
        self.assertEqual(self.runs("greedy", "minute", "needs"), ["0", "0", "0"])
        self.assertNotEqual(self.inside("systemctl", "is-active", "minute.timer").returncode, 0)
        self.assertEqual(self.runs("important"), before)
        for program in ("greedy", "minute", "needs", "many@4000"):
            self.assertNotEqual(self.inside("systemctl", "start", program).returncode, 0)
        self.do("systemctl", "start", "many@8")
        for program in ("greedy", "minute"):
            self.eater(program, 8, 0, "")
            self.do("systemctl", "daemon-reload")
            self.do("bash", f"{LIB}/start.sh", program)
            self.assertNotEqual(self.inside("bash", f"{LIB}/start.sh", program).returncode, 0)
        self.wait(lambda: "0" not in self.runs("greedy", "minute", "needs"))

    def test_a_guard_that_eats_comes_back_each_time(self):
        self.small_table()
        self.eater("guard", 4000, 0, "Restart=always\nRestartSec=1\n[Unit]\nStartLimitIntervalSec=0\n")
        self.do("systemctl", "daemon-reload")
        self.do("systemctl", "start", "guard")
        self.wait(lambda: int(self.do("systemctl", "show", "--value", "--property=NRestarts", "guard")) >= 6)
        self.assertEqual(self.stops(), [("guard", 1), ("guard", 2), ("guard", 3)])

    def test_a_full_group_loses_only_the_one_that_grows(self):
        self.small_table()
        self.eater("important", 88, 0, "")
        self.eater("calm", 24, 0, "")
        self.eater("grows", 4000, 0.1, "")
        self.do("systemctl", "daemon-reload")
        self.do("systemctl", "start", "important", "calm")
        self.wait(lambda: self.holds("system.slice/important.service", 88))
        self.wait(lambda: self.holds("walle.slice/calm.service", 24))
        before = self.runs("important", "calm")
        self.do("systemctl", "start", "grows")
        self.wait(lambda: ("grows", 3) in self.stops())
        self.assertEqual({program for program, _ in self.stops()}, {"grows"})
        self.assertEqual(self.runs("important", "calm"), before)
        events = self.do("cat", f"{GROUPS}/walle.slice/memory.events.local").split()
        self.assertGreaterEqual(int(events[events.index("oom") + 1]), 3)
