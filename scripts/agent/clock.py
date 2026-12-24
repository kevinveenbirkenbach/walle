import json
import os
import time
from pathlib import Path

BOOT_ID = "/proc/sys/kernel/random/boot_id"
MEMORY = "/run/walle-cleanup-clock.json"
HOUR = 3600
DAY = 24 * HOUR


def check(now):
    """Args:
        now: the time this run goes by.

    Returns:
        What to remember for the next run. `doubt` is the moment a run found
        out that the machine had started again or that its clock had jumped,
        or None. Without a memory of the last run nobody can tell, so that
        counts as well.
    """
    boot = Path(BOOT_ID).read_text(encoding="utf-8").strip()
    started = now - time.clock_gettime(time.CLOCK_BOOTTIME)
    try:
        known = json.loads(Path(MEMORY).read_text(encoding="utf-8"))
        steady = known["boot"] == boot and abs(known["started"] - started) <= HOUR
        doubt = known["doubt"] if steady else now
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        doubt = now
    return {"boot": boot, "started": started, "doubt": doubt}


def remember(memory):
    staging = Path(f"{MEMORY}.tmp")
    staging.write_text(json.dumps(memory), encoding="utf-8")
    os.replace(staging, MEMORY)
