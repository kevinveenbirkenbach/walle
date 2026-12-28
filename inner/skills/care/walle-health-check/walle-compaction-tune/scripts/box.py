import os
import re
import subprocess

KEY = "compression.threshold_tokens"
PATIENCE_SECONDS = 60
BOOT = re.compile(r"^btime (\d+)$", re.MULTILINE)
START_FIELD = 19


def started(proc):
    """Args:
        proc: the folder /proc of the container.

    Returns:
        When the container started, in seconds.
    """
    boot = BOOT.search((proc / "stat").read_text(encoding="utf-8"))
    first = (proc / "1" / "stat").read_text(encoding="utf-8").rpartition(")")[2].split()
    return int(boot[1]) + int(first[START_FIELD]) / os.sysconf("SC_CLK_TCK")


class Config:
    def __init__(self, program):
        self.program = program

    def ask(self, *words):
        return subprocess.run(
            [self.program, "config", *words], capture_output=True, text=True, stdin=subprocess.DEVNULL,
            timeout=PATIENCE_SECONDS, check=False,
        )

    def read(self):
        """Returns:
            The limit that is set, or None when there is none.

        Raises:
            SystemExit: Hermes gave no clear answer, so nothing may be changed.
        """
        answer = self.ask("get", KEY)
        said = answer.stdout.strip()
        if answer.returncode == 0 and said.isdecimal():
            return int(said)
        if said == "null" or f"Config key not set: {KEY}" in answer.stderr:
            return None
        raise SystemExit(f"Hermes gave no clear answer about {KEY}. Run `hermes config get {KEY}` and mend what it says.")

    def write(self, limit):
        self.ask("set", KEY, str(limit))
        if self.read() != limit:
            raise SystemExit(f"Hermes did not take {limit}. Run `hermes config set {KEY} {limit}` and mend what it says.")
