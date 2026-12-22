import json
import os
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from argparse import Namespace
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from walle_selfcare import config
from walle_selfcare.pi import commands
from walle_selfcare.pi.watch import Watch
from walle_selfcare.store import NAME, SPARE, Store, beside, with_store

from . import PROGRAM

HERE = Path(__file__).resolve().parent
COMMANDS = (
    *("vcgencmd", "incus", "docker", "systemctl", "curl"),
    *("ping", "ssh", "btrfs", "journalctl", "speak"),
)
FIRST, SECOND = "a" * 32, "b" * 32
START = 1_800_000_000
HEALTHY = "running\tUp 2 hours (healthy)"
ILL = "running\tUp 2 hours (unhealthy)"
ROUTER = "192.0.2.1"
ROUTES = (
    "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n"
    "eth0\t00000000\t010200C0\t0003\t0\t0\t100\t00000000\n"
)
FILES = {
    "proc/sys/kernel/random/boot_id": f"{FIRST}\n",
    "proc/meminfo": "MemTotal: 16000000 kB\nMemAvailable: 8000000 kB\n",
    "proc/net/route": ROUTES,
    "sys/devices/platform/cooling_fan/hwmon/hwmon3/fan1_input": "3000\n",
    "throttled": "0x0\n",
    "btrfs": "[/dev/sda].write_io_errs    0\n",
    "containers/ollama": HEALTHY,
    "containers/homeassistant": HEALTHY,
    "after-restart": ILL,
    "models": "qwen:4b abc 3GB\nnomic-embed-text def 1GB\n",
    "backup": "",
    "backup-box": "",
    "jobs": "",
    "calls": "",
    "messages": "",
    "urls": "",
    "signs": "",
    "etc/token": "made-up\n",
    "etc/sign_key": "made-up\n",
}


def example(name):
    """Args:
        name: pi or lookout.

    Returns:
        The example config of the repository as nested dicts.
    """
    return tomllib.loads((PROGRAM / "example" / f"{name}.toml").read_text("utf-8"))


def toml(table):
    """Args:
        table: nested dicts of plain values.

    Returns:
        The table as TOML.
    """
    plain = {k: v for k, v in table.items() if not isinstance(v, dict)}
    lines = [f"{key} = {json.dumps(value)}" for key, value in plain.items()]
    for name in table.keys() - plain.keys():
        lines += [f"[{name}]", toml(table[name])]
    return "\n".join(lines) + "\n"


class Rig(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name in ("bin", "var", "run", "broken", "hang", "closed", "gone", "late"):
            (self.root / name).mkdir()
        for name in COMMANDS:
            (self.root / "bin" / name).symlink_to(HERE / "stand_in.sh")
        for name, text in FILES.items():
            self.write(name, text)
        self.now, self.up = START, 600
        self.config = example("pi")
        self.config["act"] = True
        self.config["disk"]["paths"] = ["/"]
        self.set_temperature(50)
        path = f"{self.root / 'bin'}:{os.environ['PATH']}"
        self.enter({"STAND": str(self.root), "PATH": path})

    def enter(self, values):
        """Args:
            values: environment of the stand-in commands.
        """
        change = patch.dict(os.environ, values)
        change.start()
        self.addCleanup(change.stop)
        self.log = StringIO()
        quiet = redirect_stderr(self.log)
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def write(self, name, text):
        """Args:
            name: path below the stand-in machine.
            text: new content.
        """
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def read(self, name):
        """Args:
            name: path below the stand-in machine.

        Returns:
            Its content.
        """
        return (self.root / name).read_text(encoding="utf-8")

    def set_temperature(self, degrees):
        """Args:
            degrees: what the stand-in sensor shows from now on.
        """
        self.write("sys/class/thermal/thermal_zone0/temp", f"{round(degrees * 1000)}\n")

    def place(self):
        """Returns:
            The arguments the program gets for this machine.
        """
        self.write("proc/uptime", f"{self.up}.00 1.00\n")
        self.write("etc/pi.toml", toml(self.config))
        return Namespace(
            root=self.root,
            etc=self.root / "etc",
            var=self.root / "var",
            instance="walle",
            project="default",
        )

    def store(self):
        """Returns:
            The value file in use, closed again at the end of the test.
        """
        spare = self.root / SPARE / NAME
        store = Store(spare if spare.exists() else self.root / "var" / NAME)
        self.addCleanup(store.close)
        return store

    def minute(self, degrees):
        """Args:
            degrees: temperature of this minute.

        Returns:
            The messages the owner got in it.
        """
        self.set_temperature(degrees)
        place, before = self.place(), len(self.messages())
        table = config.load(place.etc / "pi.toml", config.PI)
        with_store(place, lambda store: Watch(place, table, store, self.now).run())
        self.pass_time(60)
        return self.messages()[before:]

    def sign(self):
        """Returns:
            True when the second machine took the sign of life.
        """
        place = self.place()
        table = config.load(place.etc / "pi.toml", config.PI)
        return beside(place, lambda store: commands.sign(place, table, store, self.now))

    def pass_time(self, seconds):
        """Args:
            seconds: how far clock and uptime go on.
        """
        self.now += seconds
        self.up += seconds

    def start_again(self, boot):
        """Args:
            boot: id of the new start.
        """
        self.write("proc/sys/kernel/random/boot_id", f"{boot}\n")
        self.up = 60

    def start_program(self, task):
        """Args:
            task: watch, sign, goodbye, why, check or release.

        Returns:
            The running program, as systemd starts it.
        """
        place = self.place()
        words = [sys.executable, "-m", "walle_selfcare", task]
        for name in ("root", "instance", "project", "etc", "var"):
            words += [f"--{name}", str(getattr(place, name))]
        return subprocess.Popen(
            words,
            cwd=PROGRAM,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def finish(self, task):
        """Args:
            task: as for start_program.

        Returns:
            Exit status, standard output and standard error.
        """
        with self.start_program(task) as program:
            said, complained = program.communicate(timeout=60)
        return program.returncode, said, complained

    def get_too_hot(self):
        """Returns:
            Exit status of the goodbye while the system goes down because of heat.
        """
        self.now = int(time.time())
        for _ in range(3):
            self.minute(85)
        self.write("jobs", "7 poweroff.target start waiting\n")
        return self.finish("goodbye")[0]

    def messages(self):
        """Returns:
            Texts of all messages the owner got.
        """
        lines = self.read("messages").splitlines()
        return [json.loads(json.loads(line))["body"] for line in lines]

    def calls(self, start):
        """Args:
            start: first words of a command.

        Returns:
            Every call of it, oldest first.
        """
        lines = self.read("calls").splitlines()
        return [line for line in lines if line.startswith(start)]

    def container(self, name):
        """Args:
            name: container.

        Returns:
            running, paused or exited.
        """
        return self.read(f"containers/{name}").split("\t")[0]

    def shown(self):
        """Returns:
            The state other services of the box see.
        """
        return json.loads(self.read("run/walle/state.json"))
