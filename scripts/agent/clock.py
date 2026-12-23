import json
import os
import time
from pathlib import Path

BOOT_ID = "/proc/sys/kernel/random/boot_id"
MEMORY = Path(__file__).resolve().with_name("clock.json")
HOUR = 3600


def reading():
    now = time.time()
    return {
        "boot": Path(BOOT_ID).read_text(encoding="utf-8").strip(),
        "seen": now,
        "started": now - time.clock_gettime(time.CLOCK_BOOTTIME),
    }


def jumped(known, current, limit):
    if known["boot"] == current["boot"]:
        return abs(known["started"] - current["started"]) > HOUR
    return not 0 <= current["seen"] - known["seen"] <= limit


def check(limit):
    """Args:
        limit: seconds a machine may be off before its clock is in doubt.

    Returns:
        What to remember for the next run. `doubt` is the moment a jump was
        noticed, or None.
    """
    current = reading()
    if not MEMORY.exists():
        return current | {"doubt": None}
    try:
        known = json.loads(MEMORY.read_text(encoding="utf-8"))
        doubt = current["seen"] if jumped(known, current, limit) else known["doubt"]
    except (ValueError, KeyError, TypeError):
        doubt = current["seen"]
    return current | {"doubt": doubt}


def remember(memory):
    staging = MEMORY.with_name(".clock.tmp")
    with staging.open("w", encoding="utf-8") as file:
        json.dump(memory, file)
        file.flush()
        os.fsync(file.fileno())
    os.replace(staging, MEMORY)
