import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path

import board as boards
import checks

LEAST_MEMORY = 2000
MOST_ATTEMPTS = 3
HEAVY = ("ffmpeg", "podprep.py", "blender", "piper")
PROGRAM = Path(__file__).with_name("video_queue.py")


def free_memory() -> int:
    with Path("/proc/meminfo").open(encoding="ascii") as lines:
        return next(int(line.split()[1]) // 1024 for line in lines if line.startswith("MemAvailable"))


def heavy_work() -> list[str]:
    """Returns:
        The heavy programs that run now, whoever started them.
    """
    found = []
    for path in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            words = path.read_bytes().split(b"\0")[:3]
        except OSError:
            continue
        found += [name for word in words if (name := os.path.basename(word.decode("utf-8", "replace"))) in HEAVY]
    return found


def claim(home: Path):
    """Returns:
        The open lock file of the place on the Pi, None while a render holds it. The lock ends with its last holder.
    """
    lock = (home / "pi.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        return None
    return lock


def settle(board: dict, home: Path, name: str) -> None:
    """Args:
        board: the board.
        home: the folder of the queue.
        name: a job that was running and does not run any more. Without a result it was killed and starts again.
    """
    job, path = board["jobs"][name], home / "runs" / f"{name}.json"
    result = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if result.get("run") != job["run"]:
        result = {"error": "the render was cut off"}
    if "proof" in result:
        job.update(state="verified", proof=result["proof"], error="")
        return
    job["attempts"] += 1
    job.update(state="ready" if job["attempts"] < MOST_ATTEMPTS else "failed", error=result["error"])
    if job["state"] == "failed":
        boards.tell(board, f"failed {name} {job['run']}", f"⚠️ Render „{name}“ auf dem Pi ist {MOST_ATTEMPTS}-mal gescheitert: {job['error']}")


def start(board: dict, home: Path, name: str, lock, now: float) -> None:
    """Args:
        board: the board.
        home: the folder of the queue.
        name: the ready job.
        lock: the claimed lock; the worker inherits it and keeps it until the render ends.
        now: the time in seconds.
    """
    job, runs = board["jobs"][name], home / "runs"
    runs.mkdir(exist_ok=True)
    job.update(state="running", run=str(now))
    words = [sys.executable, "-B", str(PROGRAM), "--home", str(home), "work", name, job["run"], str(lock.fileno())]
    with (runs / f"{name}.log").open("a") as log:
        subprocess.Popen(
            words, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, pass_fds=[lock.fileno()]
        )


def report_late(board: dict, name: str, now: float) -> None:
    job = board["jobs"][name]
    minutes = int((now - float(job["run"])) // 60)
    if minutes > 3 * job["minutes"]:
        text = f"⏳ Render „{name}“ läuft auf dem Pi seit {minutes} Minuten, erwartet waren {job['minutes']}."
        boards.tell(board, f"late {name} {job['run']}", text)


def step(board: dict, home: Path, now: float) -> None:
    """Settle what ended and start the next render, when the Pi has room for it."""
    running = boards.ordered(board, "pi", ("running",))
    lock = claim(home)
    if lock is None:
        for name in running:
            report_late(board, name, now)
        return
    with lock:
        for name in running:
            settle(board, home, name)
        ready = boards.ordered(board, "pi", ("ready",))
        if ready and free_memory() >= LEAST_MEMORY and not heavy_work():
            start(board, home, ready[0], lock, now)


def work(home: Path, name: str, run: str, lock: int) -> None:
    """Args:
        home: the folder of the queue.
        name: the job to render; a job without a command is only checked.
        run: number of this run, so that an old result is never taken for a new one.
        lock: file number of the inherited lock.
    """
    with boards.opened(home) as board:
        job = dict(boards.find(board, name))
    result = {"run": run}
    try:
        if job["command"]:
            subprocess.run(["nice", *job["command"]], cwd=job["folder"] or None, stdin=subprocess.DEVNULL, check=True)
        result["proof"] = checks.film(job)
    except (subprocess.CalledProcessError, OSError, ValueError, checks.Bad) as error:
        result["error"] = str(error)[-300:]
    boards.replace(home / "runs" / f"{name}.json", json.dumps(result))
    os.close(lock)
