import json
import os
import subprocess
import sys
import time
from pathlib import Path

HOME = Path("/opt/data/model-unload")
PROC = Path("/proc")
SENSOR = Path("/sys/class/thermal/thermal_zone0/temp")
OLLAMA = ("sudo", "-n", "/usr/bin/docker", "exec", "ollama", "ollama")
SERVER = b"llama-server"
KEEP_ROWS = 2016
IDLE_SHARE = 0.02
SHORTEST, LONGEST = 120, 900
LAST_LOOK = 2
STILL = 0.1
NOTHING = {"at": 0, "cpu": {}}


def servers():
    """Returns:
        CPU seconds of each running model server, by process and start time, so that a new process never
        inherits the number of an old one.
    """
    ticks, found = os.sysconf("SC_CLK_TCK"), {}
    for folder in PROC.iterdir():
        if not folder.name.isdigit():
            continue
        try:
            if SERVER not in (folder / "cmdline").read_bytes().split(b"\0")[0]:
                continue
            fields = (folder / "stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()
        except OSError:
            continue
        found[f"{folder.name}-{fields[19]}"] = (int(fields[11]) + int(fields[12])) / ticks
    return found


def ask(*words):
    """Args:
        words: command of ollama.

    Returns:
        What it prints, None when it fails or gives no answer.
    """
    try:
        done = subprocess.run([*OLLAMA, *words], capture_output=True, text=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout


def loaded():
    text = ask("ps")
    return None if text is None else [line.split()[0] for line in text.splitlines()[1:] if line.strip()]


def is_quiet(before, cpu, most):
    """Args:
        before: CPU seconds of an earlier look.
        cpu: those of now.
        most: CPU seconds one server may have used in between.

    Returns:
        Whether every server was there before and did nothing since. Without a server nothing is known.
    """
    return bool(cpu) and all(key in before and used - before[key] < most for key, used in cpu.items())


def is_idle(before, cpu, now):
    passed = now - before["at"]
    if not SHORTEST <= passed <= LONGEST or not is_quiet(before["cpu"], cpu, IDLE_SHARE * passed):
        return False
    time.sleep(LAST_LOOK)
    return is_quiet(cpu, servers(), STILL)


def temperature():
    try:
        return int(SENSOR.read_text(encoding="utf-8")) / 1000
    except (OSError, ValueError):
        return None


def free_memory():
    rows = (PROC / "meminfo").read_text(encoding="utf-8").splitlines()
    return next(int(row.split()[1]) // 1024 for row in rows if row.startswith("MemAvailable"))


def remembered(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return NOTHING


def write(path, text):
    fresh = path.with_suffix(".new")
    fresh.write_text(text, encoding="utf-8")
    fresh.replace(path)


def note(path, row):
    rows = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    write(path, "\n".join([*rows[1 - KEEP_ROWS :], json.dumps(row)]) + "\n")


def look(home, now):
    """Args:
        home: private folder for the last look and the track.
        now: seconds since 1970.

    Returns:
        Whether ollama answered every question. The track gets its row either way.
    """
    state = home / "state.json"
    before, cpu, models = remembered(state), servers(), loaded()
    idle = models if models and is_idle(before, cpu, now) else []
    unloaded = [model for model in idle if ask("stop", model) is not None]
    row = {"at": int(now), "temp": temperature(), "free_mb": free_memory(), "load": round(os.getloadavg()[0], 2)}
    note(home / "track.jsonl", row | {"models": models, "unloaded": unloaded})
    write(state, json.dumps({"at": now, "cpu": cpu}))
    return models is not None and unloaded == idle


def main(home):
    os.umask(0o077)
    home.mkdir(exist_ok=True)
    if look(home, time.time()):
        return 0
    print("FAIL: ollama gave no answer. Look at it with: docker ps --filter name=ollama", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(HOME))
