#!/usr/bin/env python3
# Param: FAKE_PI - folder: "rules" holds the firewall table of the Pi, no such file makes the question fail, "calls" collects the phases, "<phase>" holds the lines the Pi answers, "<phase>.wait" how many seconds it needs first
# Param: $@ - an ansible ad-hoc call; the argument after -a names the script and its phase, or the command that lists the firewall
import os
import signal
import sys
import time
from pathlib import Path

GREEN = "\033[0;32m"


def interrupted(_number, _frame):
    sys.exit(99)


signal.signal(signal.SIGINT, interrupted)
pi = Path(os.environ["FAKE_PI"])
if "ansible.builtin.raw" in sys.argv:
    print("walle | CHANGED | rc=0 >>\n" + (pi / "rules").read_text())
    sys.exit()
phase = sys.argv[sys.argv.index("-a") + 1].split()[1]
with (pi / "calls").open("a") as calls:
    calls.write(f"{phase}\n")
wait = pi / f"{phase}.wait"
time.sleep(float(wait.read_text()) if wait.exists() else 0.2)
colour = GREEN if os.environ["ANSIBLE_FORCE_COLOR"] == "1" else ""
print("walle | CHANGED => \n    changed: true\n    stdout: |-")
for line in (pi / phase).read_text().splitlines():
    print(f"{colour}        {line}")
print("    stdout_lines: <omitted>")
